#!/usr/bin/env bash
# A short, no-GPU probe from the public source tree; does not start a viewer.
set -euo pipefail
scripts=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
runtime="${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}"
mkdir -p -- "$runtime/runs"
output=$(mktemp -d "$runtime/runs/public-smoke-XXXXXXXX")
bash "$scripts/run-lekiwi.sh" check --output "$output/check"
bash "$scripts/run-lekiwi.sh" push --output "$output/push"
printf '\nReports: %s/check and %s/push\n' "$output" "$output"
