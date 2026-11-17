#!/usr/bin/env bash
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export UV_SYSTEM_CERTS=true UV_HTTP_TIMEOUT=60 UV_HTTP_RETRIES=1 UV_CONCURRENT_DOWNLOADS=4
if [ -n "${SRTP_PROXY_PORT:-}" ]; then
  host=$(ip route show default | awk 'NR==1 {print $3}')
  export http_proxy="http://$host:$SRTP_PROXY_PORT" https_proxy="http://$host:$SRTP_PROXY_PORT"
fi
cd "${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
mkdir -p "$HOME/projects/srtp-lekiwi"
# Keep upstream torch/torchvision versions, selecting official Blackwell-capable wheels.
uv pip install --python .venv/bin/python --index https://download.pytorch.org/whl/cu128 'torch==2.7.1' 'torchvision==0.22.1'
uv export --frozen --package lekiwi-sim --package lekiwi-teleoperate --package lekiwi-lerobot --no-hashes --no-emit-workspace --format requirements-txt > "$HOME/projects/srtp-lekiwi/upstream-requirements.txt"
# The official cu128 wheel supplies its own matching NVIDIA runtime dependencies.
sed '/^nvidia-/d' "$HOME/projects/srtp-lekiwi/upstream-requirements.txt" > "$HOME/projects/srtp-lekiwi/native-requirements.txt"
uv pip install --python .venv/bin/python -r "$HOME/projects/srtp-lekiwi/native-requirements.txt"
uv pip install --python .venv/bin/python --no-deps -e packages/lekiwi_sim -e packages/lekiwi_teleoperate -e packages/lekiwi_lerobot
uv pip check --python .venv/bin/python
.venv/bin/python -c 'import torch; print(torch.__version__, torch.version.cuda, torch.cuda.get_device_name()); print((torch.ones(64,64,device="cuda") @ torch.ones(64,64,device="cuda"))[0,0].item())'
