#!/bin/bash
set -euo pipefail

SRC="/Users/hsz/.config/gemini/com.tun.sharded.plist"
DST="/Library/LaunchDaemons/com.tun.sharded.plist"

if [[ ! -r "$SRC" ]]; then
  echo "missing source plist: $SRC" >&2
  exit 1
fi

launchctl bootout system/com.tun.sharded >/dev/null 2>&1 || true
cp "$SRC" "$DST"
chown root:wheel "$DST"
chmod 644 "$DST"
launchctl bootstrap system "$DST"
launchctl enable system/com.tun.sharded
echo "com.tun.sharded installed and bootstrapped"
