#!/usr/bin/env bash
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
runtime="${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}"
export PATH="$HOME/.local/bin:$PATH"
if [ ! -x "$repo/.venv/bin/python" ]; then
  printf 'LeKiwi environment missing. Run bash scripts/setup-lekiwi.sh with the same LEKIWI_ROOT.\n' >&2
  exit 1
fi
mkdir -p -- "$runtime/runs"
export PYTHONPATH="$runtime:$repo/packages/lekiwi_teleoperate${PYTHONPATH:+:$PYTHONPATH}"
# Keep execution on the Linux filesystem; this project retains the reusable sources.
cp -a "$project/extension/." "$runtime/"
if [ "${1:-}" = host ]; then
  shift
  exec "$repo/.venv/bin/python" -m srtp_lekiwi.bridge "$@"
fi
if [ "${1:-}" = live-session ]; then
  shift
  exec "$repo/.venv/bin/python" -u -m srtp_lekiwi.live_session "$@"
fi
case "${1:-}" in
  review-view|review-batch|import-assets)
    review_module="${1//-/_}"
    shift
    exec "$repo/.venv/bin/python" -m "srtp_lekiwi.$review_module" "$@"
    ;;
esac
exec "$repo/.venv/bin/python" -m srtp_lekiwi.cli "$@"
