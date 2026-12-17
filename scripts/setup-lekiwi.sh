#!/usr/bin/env bash
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/uv}"
export UV_HTTP_TIMEOUT=30
export UV_HTTP_RETRIES=1
export UV_SYSTEM_CERTS=true
if [ -n "${SRTP_PROXY_PORT:-}" ]; then
  host=$(ip route show default | awk 'NR==1 {print $3}')
  export http_proxy="http://$host:$SRTP_PROXY_PORT" https_proxy="http://$host:$SRTP_PROXY_PORT"
fi
if ! command -v uv >/dev/null; then
  installer=$(mktemp)
  curl --fail --location --retry 2 --connect-timeout 15 --max-time 120 https://astral.sh/uv/install.sh -o "$installer"
  UV_NO_MODIFY_PATH=1 sh "$installer"
  rm -f "$installer"
fi
uv --version
repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
runtime="${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}"
expected="${LEKIWI_REF:-32cf6a69eb320cc22620cdaa529e35f20fc12b1f}"
if [[ "$repo" != /* || "$runtime" != /* ]]; then
  printf 'LEKIWI_ROOT and SRTP_LEKIWI_ROOT must be absolute WSL/Linux paths.\n' >&2
  exit 2
fi
if [ ! -e "$repo" ]; then
  mkdir -p -- "$(dirname -- "$repo")"
  git clone https://github.com/Ekumen-OS/lekiwi.git "$repo"
  git -C "$repo" checkout --detach "$expected"
fi
cd "$repo"
if [ "$(git rev-parse HEAD)" != "$expected" ]; then
  echo "Existing checkout differs from LEKIWI_REF=$expected; use another LEKIWI_ROOT or inspect the checkout." >&2
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.12 .venv
fi
mkdir -p -- "$runtime/runs"
# Install only the physics layer. Learning/CUDA are optional.
mapfile -t physics < <(.venv/bin/python - <<'PY'
import tomllib
lock = tomllib.load(open('uv.lock', 'rb'))
for package in lock['package']:
    if package['name'] in ('mujoco', 'numpy', 'pyzmq'):
        print(f"{package['name']}=={package['version']}")
PY
)
uv pip install --python .venv/bin/python "${physics[@]}"
uv pip install --python .venv/bin/python --no-deps -e packages/lekiwi_sim
.venv/bin/python -c 'from lekiwi_sim.standalone_mujoco_sim import get_scene_path; from pathlib import Path; assert Path(get_scene_path()).is_file()'
printf 'LeKiwi physics ready. From the SRTP source directory, run: bash scripts/smoke-lekiwi.sh\n'
