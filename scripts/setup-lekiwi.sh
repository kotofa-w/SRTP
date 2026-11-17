#!/usr/bin/env bash
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export UV_CACHE_DIR="$HOME/.cache/uv"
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
mkdir -p "$HOME/projects"
if [ ! -e "$HOME/projects/lekiwi" ]; then
  git clone https://github.com/Ekumen-OS/lekiwi.git "$HOME/projects/lekiwi"
  git -C "$HOME/projects/lekiwi" checkout --detach "${LEKIWI_REF:-32cf6a69eb320cc22620cdaa529e35f20fc12b1f}"
fi
cd "$HOME/projects/lekiwi"
expected="${LEKIWI_REF:-32cf6a69eb320cc22620cdaa529e35f20fc12b1f}"
if [ "$(git rev-parse HEAD)" != "$expected" ]; then
  echo "Existing checkout differs from LEKIWI_REF=$expected; inspect it before installing." >&2
  exit 1
fi
git remote -v
git rev-parse HEAD
git status --short
printf '\n--- package requirements ---\n'
cat packages/lekiwi_sim/pyproject.toml
cat packages/lekiwi_teleoperate/pyproject.toml
find . -name AGENTS.md -not -path './.git/*' -print
if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.12 .venv
fi
# Install the small physics layer first; the pinned LeRobot/GPU stack follows.
mapfile -t physics < <(python3 - <<'PY'
import tomllib
lock = tomllib.load(open('uv.lock', 'rb'))
for package in lock['package']:
    if package['name'] in ('mujoco', 'numpy', 'pyzmq'):
        print(f"{package['name']}=={package['version']}")
PY
)
uv pip install --python .venv/bin/python "${physics[@]}"
uv pip install --python .venv/bin/python --no-deps -e packages/lekiwi_sim
