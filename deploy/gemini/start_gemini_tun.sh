#!/bin/bash
set -euo pipefail

BIN="$HOME/Library/Application Support/v2rayN/bin/sing_box/sing-box"
CFG="$HOME/.config/gemini/tun-config.json"

if [[ ! -x "$BIN" ]]; then
  echo "sing-box not found: $BIN" >&2
  exit 1
fi
if [[ ! -r "$CFG" ]]; then
  echo "TUN config not found: $CFG" >&2
  exit 1
fi

echo "Starting Gemini TUN proxy via 127.0.0.1:10808 (sudo password required)."
exec sudo -k "$BIN" run -c "$CFG" --disable-color
