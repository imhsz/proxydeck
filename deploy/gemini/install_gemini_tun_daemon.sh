#!/bin/bash
set -euo pipefail

SRC="/tmp/com.gemini.tun.plist"
DST="/Library/LaunchDaemons/com.gemini.tun.plist"

if [[ ! -r "$SRC" ]]; then
  echo "missing source plist: $SRC" >&2
  exit 1
fi

launchctl bootout system/com.gemini.tun >/dev/null 2>&1 || true
cp "$SRC" "$DST"
chown root:wheel "$DST"
chmod 644 "$DST"
launchctl bootstrap system "$DST"
launchctl enable system/com.gemini.tun
echo "com.gemini.tun installed and bootstrapped"
