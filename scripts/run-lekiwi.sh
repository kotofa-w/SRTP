#!/usr/bin/env bash
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
runtime="${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}"
export PATH="$HOME/.local/bin:$PATH"
export PYTHONPATH="$repo/packages/lekiwi_teleoperate${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$runtime"
# Keep execution on the Linux filesystem; this project retains the reusable sources.
cp -a "$project/extension/." "$runtime/"
if ! "$repo/.venv/bin/python" -c 'import srtp_lekiwi' 2>/dev/null; then
  uv pip install --python "$repo/.venv/bin/python" --no-deps -e "$runtime" >/dev/null
fi
if [ "${1:-}" = host ]; then
  shift
  exec "$repo/.venv/bin/python" -m srtp_lekiwi.bridge "$@"
fi
exec "$repo/.venv/bin/python" -m srtp_lekiwi.cli "$@"
