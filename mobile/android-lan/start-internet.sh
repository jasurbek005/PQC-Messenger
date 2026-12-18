#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -f SHA256SUMS ]]; then sha256sum --quiet -c SHA256SUMS; fi
if ! python3 -c 'import aiohttp, qrcode' 2>/dev/null; then
  echo "Kali terminalida sudo apt install python3-aiohttp python3-qrcode buyrug‘ini bajaring."
  exit 1
fi
if ! command -v cloudflared >/dev/null; then
  [[ $(uname -sm) == 'Linux x86_64' ]] || { echo "cloudflared ni o‘rnating."; exit 1; }
  bin="${XDG_CACHE_HOME:-$HOME/.cache}/pqcm-2026.12.1"
  mkdir -p "$bin"
  hash=0b11d07d65a43a66da5f9a883a8defe8aa5da0d69b4cfcf461601cd32cbf7657
  if ! printf '%s  %s\n' "$hash" "$bin/cloudflared" | sha256sum -c --quiet - 2>/dev/null; then
    echo "Cloudflare tunnel dasturi yuklanmoqda…"
    temp=$(mktemp "$bin/download.XXXXXX")
    trap 'rm -f -- "$temp"' EXIT
    curl -fL --retry 2 --proto '=https' --proto-redir '=https' \
      https://github.com/cloudflare/cloudflared/releases/download/2026.12.1/cloudflared-linux-amd64 -o "$temp"
    printf '%s  %s\n' "$hash" "$temp" | sha256sum -c -
    chmod 700 "$temp"
    mv -f "$temp" "$bin/cloudflared"
  fi
  export PATH="$bin:$PATH"
fi
exec python3 -B pqc_net.py "$@"
