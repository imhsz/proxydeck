#!/bin/bash
set -u

XRAY="$HOME/Library/Application Support/v2rayN/bin/xray/xray"
CONFIG_DIR="$HOME/Library/Application Support/v2rayN/binConfigs"
CONFIG="$CONFIG_DIR/config.json"
LOG="$HOME/.config/gemini/proxy-watchdog.log"
export XRAY_LOCATION_ASSET="$HOME/Library/Application Support/v2rayN/bin"

mkdir -p "$HOME/.config/gemini"
while true; do
  if ! /usr/sbin/lsof -nP -iTCP:10808 -sTCP:LISTEN >/dev/null 2>&1; then
    if [[ -x "$XRAY" && -r "$CONFIG" ]]; then
      echo "$(date -u +%FT%TZ) 10808 missing, starting xray" >> "$LOG"
      (
        cd "$CONFIG_DIR" || exit 1
        "$XRAY" run -c "$CONFIG" >> "$LOG" 2>&1
      ) &
      sleep 3
    else
      echo "$(date -u +%FT%TZ) xray or config missing" >> "$LOG"
    fi
  fi
  sleep 10
done
