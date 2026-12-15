#!/bin/bash
set -euo pipefail

CONFIG_DIR="$HOME/.config/gemini"
APP="$HOME/Applications/Gemini.app"
SRC="$CONFIG_DIR/com.tun.sharded.plist"

if [[ ! -r "$SRC" ]]; then
  echo "缺少 66 原版 TUN 守护配置：$SRC" >&2
  exit 1
fi

cp "$SRC" /tmp/com.tun.sharded.plist
cp "$CONFIG_DIR/install_gemini_tun_daemon.sh" /tmp/install_gemini_tun_daemon.sh
chmod 700 /tmp/install_gemini_tun_daemon.sh

osascript -e 'do shell script "bash /tmp/install_gemini_tun_daemon.sh" with administrator privileges'

echo "TUN 守护已安装，正在打开 Gemini…"
open "$APP"
