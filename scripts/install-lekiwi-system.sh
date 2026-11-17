#!/usr/bin/env bash
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then
  echo 'Run this script as WSL root for the system FFmpeg dependency.' >&2
  exit 1
fi
if ! command -v ffmpeg >/dev/null; then
  if [ -n "${SRTP_PROXY_PORT:-}" ]; then
    host=$(ip route show default | awk 'NR==1 {print $3}')
    export http_proxy="http://$host:$SRTP_PROXY_PORT" https_proxy="http://$host:$SRTP_PROXY_PORT"
  fi
  apt-get install -y --no-install-recommends ffmpeg
fi
ffmpeg -version | head -n 1
