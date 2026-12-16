#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" = 0
repo=${1:?owner/growth-inbox}
[[ "$repo" =~ ^[a-zA-Z0-9-]+/growth-inbox$ ]]
target=/opt/growth-dashboard
secret=/etc/growth-inbox
test -s "$secret/id_ed25519"
# OpenSSH needs a passwd entry even on minimal systems without libnss-systemd.
if ! getent passwd growth-reader >/dev/null; then
  useradd --system --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin growth-reader
fi
test "$(getent passwd growth-reader | cut -d: -f6-7)" = "/nonexistent:/usr/sbin/nologin"
cmp "$target/bank.json" bank.json
api=http://127.0.0.1:8787/api/version
store=$(curl -fsS -H 'X-Growth: 1' "$api" | python3 -c 'import json,sys;print(json.load(sys.stdin)["store"])')
[[ "$store" =~ ^[a-f0-9]{24}$ ]]
if [[ -e "$secret/settings" ]]; then
  grep -Fxq "STORE=$store" "$secret/settings"
  grep -Fxq "REPOSITORY=$repo" "$secret/settings"
else
  (umask 077
   printf 'STORE=%s\nREPOSITORY=%s\n' "$store" "$repo" > "$secret/settings")
fi
backup=$(mktemp -d "$secret/backup.XXXXXXXX")
cp -p "$target/server.py" "$target/model.py" "$target/static/app.js" "$backup/"
for f in inbox.py github_known_hosts; do
  if [[ -f "$target/$f" ]]; then cp -p "$target/$f" "$backup/"; fi
done
unit=/etc/systemd/system/growth-inbox.service
if [[ -f "$unit" ]]; then cp -p "$unit" "$backup/"; fi
echo "Program backup: $backup"
if systemctl is-active --quiet growth-inbox.service; then
  systemctl stop growth-inbox.service
fi
install -m 644 inbox.py deploy/github_known_hosts "$target/"
install -m 644 deploy/growth-inbox.service "$unit"
systemctl daemon-reload
systemd-analyze verify "$unit"
install -m 644 model.py server.py "$target/"
install -m 644 static/app.js "$target/static/app.js"
systemctl restart growth-dashboard.service
if ! curl -fsS --retry 5 --retry-connrefused --retry-delay 1 -H 'X-Growth: 1' "$api"; then
  install -m 644 "$backup/model.py" "$backup/server.py" "$target/"
  install -m 644 "$backup/app.js" "$target/static/app.js"
  systemctl restart growth-dashboard.service
  if [[ -f "$backup/inbox.py" ]]; then
    install -m 644 "$backup/inbox.py" "$target/"
    systemctl restart growth-inbox.service
  fi
  exit 1
fi
systemctl enable growth-inbox.service
systemctl restart growth-inbox.service
