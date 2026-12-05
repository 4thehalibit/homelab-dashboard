#!/bin/bash
# Run as root on EACH Proxmox node (not on the dashboard host). Safe to rerun.
#   ./install-node.sh              daily "OS updates pending" report to a Kuma push monitor
#   ./install-node.sh 1031 1032    ...and also weekly apt upgrades of those containers (CT ids), Sundays 04:45
# It only creates example config files; you fill in the Kuma push URLs (see docs/setup.md).
set -euo pipefail
cd "$(dirname "$0")"

install -m 755 hostscripts/apt-pending /usr/local/sbin/apt-pending
[ -f /etc/default/apt-pending ] || { printf 'PUSH=http://KUMA_IP/api/push/YOUR_TOKEN\n' > /etc/default/apt-pending; chmod 600 /etc/default/apt-pending; echo "EDIT /etc/default/apt-pending"; }
install -m 644 cron/apt-pending /etc/cron.d/apt-pending

if [ $# -gt 0 ]; then
  install -m 755 hostscripts/homelab-update /usr/local/sbin/homelab-update
  [ -f /etc/default/homelab-update ] || { printf '# PUSH_NODE: Kuma push monitor for this node (goes down if an update fails)\nPUSH_NODE=\n# PUSH_<CTID>: only for Pi-hole containers\n' > /etc/default/homelab-update; chmod 600 /etc/default/homelab-update; echo "EDIT /etc/default/homelab-update"; }
  printf '# Weekly container updates (schedule after your backups)\n45 4 * * 0 root /usr/local/sbin/homelab-update %s >>/var/log/homelab-update.log 2>&1\n' "$*" > /etc/cron.d/homelab-update
fi

echo "Installed. Test:  DRY=1 /usr/local/sbin/apt-pending     (prints what it would report, sends nothing)"
