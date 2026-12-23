#!/usr/bin/env bash
# 用备份覆盖当前数据库与上传文件。现有数据会丢失，执行前请先备份。
#   deploy/restore.sh backups/ragkb-20260101-020000
#   deploy/restore.sh --yes <目录>    跳过确认，供演练脚本使用
set -euo pipefail

confirmed=false
if [[ "${1:-}" == "--yes" ]]; then
  confirmed=true
  shift
fi
[[ $# -eq 1 && -d "$1" ]] || { echo "用法：deploy/restore.sh [--yes] <备份目录>" >&2; exit 2; }
source="$(cd "$1" && pwd)"
cd "$(dirname "$0")/.."
export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml:compose.app.yml}"

# Linux 通常自带 sha256sum，macOS 自带 shasum
sha256() { if command -v sha256sum > /dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

(cd "$source" && sha256 -c SHA256SUMS)

if ! $confirmed; then
  echo "将用 $source 覆盖当前全部数据，此操作不能撤销。"
  read -r -p "输入 restore 继续：" answer
  [[ "$answer" == "restore" ]] || { echo "已取消"; exit 1; }
fi

docker compose stop web api worker
docker compose up -d --wait postgres redis
# 单个事务内恢复，中途失败时数据库保持原样
docker compose exec -T postgres sh -c '
  exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    --clean --if-exists --no-owner --single-transaction --exit-on-error' \
  < "$source/database.dump"
docker compose run --rm -T --no-deps --entrypoint sh api -c '
  cd /var/lib/rag-kb && rm -rf documents && exec tar -xzf -' \
  < "$source/files.tar.gz"
# 缓存中的回答来自恢复前的数据
docker compose exec -T redis redis-cli FLUSHDB > /dev/null
# 备份来自旧版本时，migrate 会先把数据库升级到当前版本
docker compose up -d --wait
echo "恢复完成"
