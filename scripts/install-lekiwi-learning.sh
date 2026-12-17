#!/usr/bin/env bash
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/uv}"
export CC="${CC:-cc}"
export UV_SYSTEM_CERTS=true UV_HTTP_TIMEOUT=60 UV_HTTP_RETRIES=2 UV_CONCURRENT_DOWNLOADS=4
case "${1:---cpu}" in
  --cpu) mode=cpu ;;
  --cuda) mode=cu128 ;;
  *) echo 'Usage: bash scripts/install-lekiwi-learning.sh [--cpu|--cuda]' >&2; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then echo 'Use one option: --cpu or --cuda.' >&2; exit 2; fi
if [ -n "${SRTP_PROXY_PORT:-}" ]; then
  host=$(ip route show default | awk 'NR==1 {print $3}')
  export http_proxy="http://$host:$SRTP_PROXY_PORT" https_proxy="http://$host:$SRTP_PROXY_PORT"
fi
repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
runtime="${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}"
[[ "$repo" == /* && "$runtime" == /* ]] || { echo 'Use absolute Linux paths for the runtime overrides.' >&2; exit 2; }
if [ ! -x "$repo/.venv/bin/python" ]; then
  echo 'Run bash scripts/setup-lekiwi.sh first with the same LEKIWI_ROOT.' >&2; exit 1
fi
if ! command -v ffmpeg >/dev/null; then
  echo 'Install system FFmpeg first (Ubuntu: sudo bash scripts/install-lekiwi-system.sh).' >&2; exit 1
fi
cd "$repo"
mkdir -p -- "$runtime/runs"
# Preinstall the chosen official torch build, and hold it while installing the root-lock stack.
constraints=$(mktemp)
requirements=$(mktemp)
trap 'rm -f -- "$constraints" "$requirements"' EXIT
printf 'torch==2.7.1+%s\ntorchvision==0.22.1+%s\n' "$mode" "$mode" > "$constraints"
uv pip install --python .venv/bin/python --index "https://download.pytorch.org/whl/$mode" -r "$constraints"
uv export --frozen --package lekiwi-sim --package lekiwi-teleoperate --package lekiwi-lerobot --no-hashes --no-emit-workspace --format requirements-txt > "$requirements"
# CPU needs no CUDA packages; the cu128 wheels provide their own matching CUDA libraries.
sed -E '/^nvidia-/d; /^triton==/d; /^torch(vision)?==/d' "$requirements" > "$runtime/native-requirements.txt"
uv pip install --python .venv/bin/python -c "$constraints" -r "$runtime/native-requirements.txt"
uv pip install --python .venv/bin/python --no-deps -e packages/lekiwi_sim -e packages/lekiwi_teleoperate -e packages/lekiwi_lerobot
uv pip check --python .venv/bin/python
.venv/bin/python - "$mode" <<'PY'
import sys
import torch
import lerobot
import torchcodec
import rerun
device = 'cpu' if sys.argv[1] == 'cpu' else 'cuda'
print(f'torch={torch.__version__} device={device}')
print((torch.ones(8,8,device=device) @ torch.ones(8,8,device=device))[0,0].item())
PY
