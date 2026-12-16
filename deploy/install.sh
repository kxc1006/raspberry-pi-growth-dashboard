#!/bin/bash
# Install from the growth source directory as pi via sudo.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" = 0
target=/opt/growth-dashboard
install -d -m 755 "$target/static"
install -m 644 model.py server.py bank.json "$target/"
install -m 644 static/{app.js,sw.js,style.css,icons.svg,index.html,LICENSE-lucide.txt} "$target/static/"
install -m 755 deploy/kiosk.sh "$target/kiosk.sh"
install -m 644 deploy/growth.service /etc/systemd/system/growth-dashboard.service
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/growth-dashboard.service
# systemd owns the private directory and assigns the service UID on start.
if [[ ! -e /var/lib/private/growth-dashboard/lan.key ]]; then
  install -d -m 700 /var/lib/private/growth-dashboard
  addr=$(ip -4 -o addr show wlan0 scope global | awk 'NR==1 {split($4,a,"/");print a[1]}')
  umask 077
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 365 \
    -subj "/CN=growth-dashboard.local" -addext "subjectAltName=DNS:growth-dashboard.local,IP:$addr" \
    -keyout /var/lib/private/growth-dashboard/lan.key -out /var/lib/private/growth-dashboard/lan.pem
fi
systemctl enable growth-dashboard.service
systemctl restart growth-dashboard.service
curl -fsS --retry 6 --retry-connrefused --retry-delay 1 http://127.0.0.1:8787/health
