#!/usr/bin/env bash
# ==============================================================================
# MuJoCo Studio Web 仿真服务一键启动脚本 (Linux / WSL / macOS)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="${1:-$(pwd)}"
HTTP_PORT="${2:-0}"

echo "=========================================================="
echo "  启动 MuJoCo Studio Web 仿真服务..."
echo "  工作空间 (Workspace): $WORKSPACE_DIR"
echo "=========================================================="

PYTHON_CMD="python3"
if ! command -v "$PYTHON_CMD" &>/dev/null; then
  PYTHON_CMD="python"
fi

# 检查虚拟环境
if [ -f "$HOME/.venvs/mujoco-studio/bin/python" ]; then
  PYTHON_CMD="$HOME/.venvs/mujoco-studio/bin/python"
fi

if ! "$PYTHON_CMD" -c "import mujoco.studio" 2>/dev/null; then
  echo "[提示] 未检测到 mujoco.studio (需要 MuJoCo >= 4.0.1)。"
  echo "正在尝试自动安装/升级: pip install --upgrade 'mujoco>=4.0.1'..."
  pip install --upgrade "mujoco>=4.0.1"
fi

ARGS=("$SCRIPT_DIR/studiod.py" "--workspace_dir=$WORKSPACE_DIR" "--open_browser")
if [ "$HTTP_PORT" -gt 0 ]; then
  ARGS+=("--http_port=$HTTP_PORT")
fi

exec "$PYTHON_CMD" "${ARGS[@]}"
