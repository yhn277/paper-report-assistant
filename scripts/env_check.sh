#!/usr/bin/env bash
# env_check.sh — bash 入口：找 Python 后转交 env_check.py（真正的检测在 Python 侧，跨平台一致）
#   用法: ./env_check.sh [--json] [--branch report|ppt]
#   退出码: 0 完备 / 1 有降级 / 2 有阻塞
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PRA_PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3 python; do
    command -v "$c" >/dev/null 2>&1 && { PY="$c"; break; }
  done
fi
[ -z "$PY" ] && { echo "✗ 找不到 Python ≥3.10（可用 PRA_PYTHON 指定）"; exit 2; }
exec "$PY" "$HERE/env_check.py" "$@"
