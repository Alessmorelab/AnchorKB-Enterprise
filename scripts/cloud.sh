#!/usr/bin/env bash
# 复用本机 Docker 基础设施，独立模型库、队列、签名与缓存。
set -euo pipefail
cd "$(dirname "$0")/.."
export USE_CLOUD=1
exec ./scripts/local.sh "$@"
