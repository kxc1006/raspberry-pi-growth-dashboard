#!/bin/bash
set -eu
export DISPLAY="${DISPLAY:-:0}"
profile="$HOME/.local/share/growth-dashboard/chromium"
mkdir -p "$profile"
xset s off || true
xset s noblank || true
xset -dpms || true
until curl -fsS --max-time 2 http://127.0.0.1:8787/health >/dev/null; do
  sleep 1
done
exec /usr/bin/chromium --kiosk --app=http://127.0.0.1:8787/?kiosk=1 --user-data-dir="$profile" \
  --password-store=basic --no-first-run --no-default-browser-check --noerrdialogs --disable-infobars \
  --disable-session-crashed-bubble --disable-translate --lang=zh-CN --disable-pinch \
  --disable-features=Translate,TranslateUI --overscroll-history-navigation=0 --touch-events=enabled
