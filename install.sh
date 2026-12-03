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
# private files have their own user, which the web-reading program is not part of
getent group aiprivate >/dev/null || groupadd --system aiprivate
id aiprivate >/dev/null 2>&1 || useradd --system -g aiprivate --home-dir /nonexistent --shell /usr/sbin/nologin aiprivate
W=/srv/ai-workspace
for d in "" digests research; do
  install -d -o "$PERSON" -g aiworkspace -m 2770 "$W/$d"
done
K="$W/knowledge"
for d in "$K" "$K"/{inbox,me,documents,essays,notes,portfolio,business,work,projects} "$W/invoices"; do
  # no links here: root must not be led to change other folders
  [ ! -L "$d" ] || { echo "Stopped: $d is a link. Replace it with a normal folder."; exit 1; }
  install -d -o "$PERSON" -g aiprivate -m 2770 "$d"
done
setfacl -m u:aiprivate:--x "$W"
# files made in Obsidian or in My Space, now or later, can be opened from both
for d in "$K" "$W/invoices"; do
  chgrp -R -h aiprivate "$d"
  setfacl -R -P -x g:aiworkspace,d:g:aiworkspace "$d" || true  # only older installs have it
  setfacl -R -P -m "u:$PERSON:rwX,g:aiprivate:rwX,o::-" "$d"
  find "$d" -type d -exec setfacl -m "d:u:$PERSON:rwX,d:g:aiprivate:rwX,d:o::-" {} +
done
install -d -o root -g aiworkspace -m 2775 /srv/ai-library

echo "3. Installing the program"
D=/opt/local-ai
install -d -m 0755 "$D"
rm -rf "$D/app" "$D/web" "$D/private"
cp -r app private web requirements.txt "$D/"
[ -x "$D/venv/bin/pip" ] || python3 -m venv "$D/venv"
"$D/venv/bin/pip" install -q --disable-pip-version-check -r "$D/requirements.txt"
"$D/venv/bin/python" -m compileall -q "$D/app" "$D/private"
chown -R root:root "$D"
chmod -R u=rwX,go=rX "$D"
rm -f /usr/local/bin/local-ai-wikipedia  # replaced by the Options page

echo "4. Setting the password"
install -d -o aiagent -g aiagent -m 0700 /var/lib/local-ai
if [ ! -f /var/lib/local-ai/auth.json ]; then
  until (cd "$D" && runuser -u aiagent -- "$D/venv/bin/python" -m app.auth); do echo "Try again."; done
fi

install -d -o aiprivate -g aiprivate -m 0700 /var/lib/local-private
if [ ! -f /var/lib/local-private/auth.json ]; then
  echo "My Space holds your private files. Choose a DIFFERENT password from the AI page."
  until (cd "$D" && runuser -u aiprivate -- env LOCALAI_STATE=/var/lib/local-private "$D/venv/bin/python" -m app.auth My Space); do echo "Try again."; done
fi

echo "5. Starting the services"
sed "s/@HOST@/$HOST/" system/local-ai.service > /etc/systemd/system/local-ai.service
cp system/local-private.service /etc/systemd/system/local-private.service
systemctl daemon-reload
systemctl enable -q local-ai local-private
systemctl restart local-ai local-private
if [ "$HOST" = 0.0.0.0 ] && command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  echo "Your firewall is on. To let home devices in, run this with your own network range:"
  echo "  sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp"
fi

for s in local-ai:8080 local-private:8081; do
  OK=
  for _ in $(seq 20); do
    curl -fs -o /dev/null "http://127.0.0.1:${s#*:}/" && OK=1 && break
    sleep 1
  done
  [ "$OK" ] || { echo "${s%:*} did not start. Send this output:"; journalctl -u "${s%:*}" -n 30 --no-pager; exit 1; }
done

echo "6. Checking that private files are closed off"
# run as each program's user, inside the same limits as the real service
if systemd-run -q --wait --pipe -p User=aiagent -p Group=aiworkspace ls "$K" >/dev/null 2>&1; then
  echo "PROBLEM: the web-reading program can see your private files. Stopping My Space."; systemctl disable -q --now local-private; exit 1
fi
if systemd-run -q --wait --pipe -p User=aiprivate -p IPAddressDeny=any -p IPAddressAllow=127.0.0.1 \
     curl -s -m 5 -o /dev/null http://1.1.1.1/ >/dev/null 2>&1; then
  echo "PROBLEM: the internet block does not work on this computer. Stopping My Space."; systemctl disable -q --now local-private; exit 1
fi
echo "   Good."

echo
echo "Done. Open http://localhost:8080 on this laptop."
echo "My Space: http://localhost:8081 (only on this laptop)"
[ "$HOST" = 0.0.0.0 ] && echo "From another home device: http://$(hostname -I | awk '{print $1}'):8080"
command -v ollama >/dev/null || echo "Ollama is missing. Install it before using the AI."
echo "Log out of Ubuntu and back in once, so you can open the files the AI saves."
