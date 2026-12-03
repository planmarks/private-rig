#!/bin/bash
# Prepares the Linux part on Windows. Run by install.ps1 as root, inside the LocalAI distribution only.
set -euo pipefail
id localai >/dev/null 2>&1 || useradd -m -s /bin/bash localai
# Closed off from Windows: no Windows disks, and no starting of Windows programs
cat > /etc/wsl.conf <<'CONF'
[boot]
systemd=true
[user]
default=localai
[automount]
enabled=false
mountFsTab=false
[interop]
enabled=false
appendWindowsPath=false
CONF
touch /etc/local-ai-marker
rm -rf /root/local-ai
mkdir -p /root/local-ai
tar -C /root/local-ai -xf "$1"
rm -f "$1"
