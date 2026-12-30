#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f .env.local ]]; then
  (umask 077
   printf 'LOCAL_DB_PASSWORD=%s\nJWT_SECRET=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env.local)
fi
python3 scripts/demo_env.py
set -a
source .env.accounts
source .env.local
set +a
export VITE_LOCAL_MODE=true LOCAL_MODE=true DEFAULT_ADMIN_USERNAME=admin
export DATABASE_URL="postgresql+asyncpg://rag:$LOCAL_DB_PASSWORD@127.0.0.1:55432/rag_local"
export REDIS_URL=redis://127.0.0.1:56379/0 CELERY_BROKER_URL=redis://127.0.0.1:56379/1 CELERY_RESULT_BACKEND=redis://127.0.0.1:56379/2
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
compose=(docker compose -f compose.local.yml)
if [[ "${USE_CLOUD:-0}" == 1 ]]; then
  if [[ ! -f .env.cloud ]]; then
    (umask 077; printf 'JWT_SECRET=%s\n' "$(openssl rand -hex 32)" > .env.cloud)
  fi
  source .env.cloud
  export JWT_SECRET LOCAL_MODE=false VITE_LOCAL_MODE=false DISK_STORAGE=true
  export DATABASE_URL="${DATABASE_URL%/*}/rag_cloud"
  export REDIS_URL=redis://127.0.0.1:56379/0 CELERY_BROKER_URL=redis://127.0.0.1:56379/5 CELERY_RESULT_BACKEND=redis://127.0.0.1:56379/6
  export COMPOSE_PROJECT_NAME=rag-kb-local
fi
case "${1:-start}" in
  stop) "${compose[@]}" stop; exit ;;
  infra) "${compose[@]}" up -d --wait; exit ;;
  compare-benchmark) shift; export PYTHONPATH="$PWD/backend"; exec backend/.venv/bin/python scripts/compare_benchmark.py "$@" ;;
  replay-agent) shift; export PYTHONPATH="$PWD/backend"; exec backend/.venv/bin/python scripts/replay_agent.py "$@" ;;
  backfill) cd backend; exec .venv/bin/python -m app.ingestion.backfill ;;
  knowledge-test) exec backend/.venv/bin/python scripts/knowledge_test.py ;;
  boundary-test) exec backend/.venv/bin/python scripts/boundary_test.py ;;
  load-test) shift; exec backend/.venv/bin/python scripts/load_test.py "$@" ;;
  crawl-corpus) shift; exec backend/.venv/bin/python scripts/crawl_corpus.py "$@" ;;
  crawl-enterprise) shift; exec backend/.venv/bin/python scripts/crawl_enterprise_corpus.py "$@" ;;
  import-corpus) shift; exec backend/.venv/bin/python scripts/import_corpus.py "$@" ;;
  test) exec backend/.venv/bin/python scripts/smoke.py ;;
  start) ;;
  *) echo 'usage: scripts/local.sh [start|infra|stop|compare-benchmark|test|knowledge-test|boundary-test|load-test|replay-agent|crawl-corpus|crawl-enterprise|import-corpus|backfill]'; exit 2 ;;
esac
"${compose[@]}" up -d --wait
if [[ "${USE_CLOUD:-0}" == 1 ]]; then
  if ! "${compose[@]}" exec -T postgres psql -U rag -d rag_local -Atc "SELECT 1 FROM pg_database WHERE datname='rag_cloud'" | grep -qx 1; then
    "${compose[@]}" exec -T postgres createdb -U rag rag_cloud
  fi
fi
(cd backend && uv sync --frozen && .venv/bin/alembic upgrade head)
if [[ ! -x frontend/node_modules/.bin/vite ]]; then
  (cd frontend && npm ci --cache "$HOME/.cache/rag-npm" --no-audit --no-fund)
fi
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM
(cd backend && exec .venv/bin/celery -A app.celery_app worker -P solo -l info) &
pids+=($!)
(cd backend && exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100) &
pids+=($!)
(cd frontend && exec node_modules/.bin/vite --host 127.0.0.1 --strictPort) &
pids+=($!)
while sleep 2; do
  for pid in "${pids[@]}"; do kill -0 "$pid" || exit 1; done
done
