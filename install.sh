#!/bin/bash
# Installs or updates Local AI on Ubuntu. Safe to run again.
#   sudo bash install.sh         page opens on the laptop only
#   sudo bash install.sh --lan   page also opens from other devices at home
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

[ "$(id -u)" = 0 ] || { echo "Run: sudo bash install.sh"; exit 1; }
PERSON="${SUDO_USER:-}"
[ -n "$PERSON" ] && [ "$PERSON" != root ] || { echo "Run this with sudo from your normal account."; exit 1; }
HOST=127.0.0.1
case "${1:-}" in
  --lan) HOST=0.0.0.0 ;;
  "") ;;
  *) echo "Unknown option: $1"; exit 1 ;;
esac

echo "1. Installing Ubuntu packages"
apt-get update -q
apt-get install -y -q python3 python3-venv curl acl
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed."; exit 1; }

echo "2. Creating the AI user and folders"
getent group aiworkspace >/dev/null || groupadd aiworkspace
id aiagent >/dev/null 2>&1 || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin -G aiworkspace aiagent
usermod -aG aiworkspace aiagent
usermod -aG aiworkspace "$PERSON"
W=/srv/ai-workspace
for d in "" knowledge knowledge/inbox knowledge/me knowledge/work knowledge/projects knowledge/portfolio \
         knowledge/notes knowledge/documents knowledge/essays digests invoices research; do
  install -d -o "$PERSON" -g aiworkspace -m 2770 "$W/$d"
done
# files made in Obsidian, now or later, stay shared with the knowledgebase group
setfacl -R -P -m g:aiworkspace:rwX "$W/knowledge"
find "$W/knowledge" -type d -exec setfacl -m d:g:aiworkspace:rwX,d:o::- {} +
install -d -o root -g aiworkspace -m 2775 /srv/ai-library

echo "3. Installing the program"
D=/opt/local-ai
install -d -m 0755 "$D"
rm -rf "$D/app" "$D/web"
cp -r app web requirements.txt "$D/"
[ -x "$D/venv/bin/pip" ] || python3 -m venv "$D/venv"
"$D/venv/bin/pip" install -q --disable-pip-version-check -r "$D/requirements.txt"
"$D/venv/bin/python" -m compileall -q "$D/app"
chown -R root:root "$D"
chmod -R u=rwX,go=rX "$D"
rm -f /usr/local/bin/local-ai-wikipedia  # replaced by the Options page

echo "4. Setting the password"
install -d -o aiagent -g aiagent -m 0700 /var/lib/local-ai
if [ ! -f /var/lib/local-ai/auth.json ]; then
  until (cd "$D" && runuser -u aiagent -- "$D/venv/bin/python" -m app.auth); do echo "Try again."; done
fi

echo "5. Starting the service"
sed "s/@HOST@/$HOST/" system/local-ai.service > /etc/systemd/system/local-ai.service
systemctl daemon-reload
systemctl enable -q local-ai
systemctl restart local-ai
if [ "$HOST" = 0.0.0.0 ] && command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  echo "Your firewall is on. To let home devices in, run this with your own network range:"
  echo "  sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp"
fi

for _ in $(seq 20); do
  curl -fs -o /dev/null http://127.0.0.1:8080/ && OK=1 && break
  sleep 1
done
[ "${OK:-}" ] || { echo "The service did not start. Send this output:"; journalctl -u local-ai -n 30 --no-pager; exit 1; }

echo
echo "Done. Open http://localhost:8080 on this laptop."
[ "$HOST" = 0.0.0.0 ] && echo "From another home device: http://$(hostname -I | awk '{print $1}'):8080"
command -v ollama >/dev/null || echo "Ollama is missing. Install it before using the AI."
echo "Log out of Ubuntu and back in once, so you can open the files the AI saves."
