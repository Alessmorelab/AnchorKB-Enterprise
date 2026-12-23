#!/usr/bin/env bash
# 备份容器部署的数据库与上传文件。
#   deploy/backup.sh [目录]        默认 ./backups
#   KEEP=14 deploy/backup.sh      只保留最近 14 份，默认 14，0 表示全部保留
# 每天凌晨两点执行：0 2 * * * cd /path/to/repo && deploy/backup.sh >> backup.log 2>&1
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml:compose.app.yml}"

# Linux 通常自带 sha256sum，macOS 自带 shasum
sha256() { if command -v sha256sum > /dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

root="${1:-backups}"
keep="${KEEP:-14}"
[[ "$keep" =~ ^[0-9]+$ ]] || { echo "KEEP 必须是数字" >&2; exit 2; }
name="ragkb-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$root"
work="$(mktemp -d "$root/.partial-XXXXXX")"
trap 'rm -rf "$work"' EXIT

# 先备份数据库再备份文件：期间新增的文件多余但无害，反过来则会缺文件
docker compose exec -T postgres \
  sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$work/database.dump"
docker compose exec -T api sh -c \
  'cd /var/lib/rag-kb && mkdir -p documents && exec tar -czf - documents' > "$work/files.tar.gz"

# 能完整读出目录才算成功，避免留下截断的备份
docker compose exec -T postgres pg_restore --list < "$work/database.dump" > /dev/null
tar -tzf "$work/files.tar.gz" > /dev/null
(cd "$work" && sha256 database.dump files.tar.gz > SHA256SUMS)

mv "$work" "$root/$name"
trap - EXIT
echo "备份完成：$root/$name（$(du -sh "$root/$name" | cut -f1)）"

if ((keep > 0)); then
  find "$root" -mindepth 1 -maxdepth 1 -type d -name 'ragkb-[0-9]*-[0-9]*' | sort -r |
    tail -n "+$((keep + 1))" | while IFS= read -r old; do
    rm -rf "$old"
    echo "已删除旧备份：$old"
  done
fi
