#!/usr/bin/env bash
# 只启动本项目这一套 Hermes（Linux 版 scripts/hermes.ps1）。
# 用法（用部署用户执行）：
#   sudo -u xwhermes /opt/xw-hemres/scripts/linux/hermes.sh            # 对话
#   sudo -u xwhermes /opt/xw-hemres/scripts/linux/hermes.sh gateway run
# 不要在服务器上直接敲 hermes，那会进到别的 Hermes 环境。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
set -a
# shellcheck disable=SC1091
. "$ROOT/scripts/linux/xw03.env"
set +a

# 只认本项目自己的启动器，不用 command -v hermes（可能找到其他 Hermes）
HERMES_BIN=""
for cand in "$HOME/.local/bin/hermes" "$ROOT/hermes-agent/venv/bin/hermes" "$ROOT/hermes-agent/.venv/bin/hermes"; do
    if [ -x "$cand" ]; then HERMES_BIN="$cand"; break; fi
done
if [ -z "$HERMES_BIN" ]; then
    echo "未找到本套 Hermes 启动器: $HERMES_BIN ，请先执行 scripts/linux/install.sh" >&2
    exit 1
fi

cd "$ROOT"
exec "$HERMES_BIN" "$@"
