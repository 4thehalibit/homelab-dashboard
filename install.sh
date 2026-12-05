#!/bin/bash
# Installs the dashboard + Diun watcher on THIS Debian/Ubuntu host (run as root, e.g. in a small LXC).
# Safe to rerun. Does not touch secrets: it creates example env files for you to fill in.
set -euo pipefail
cd "$(dirname "$0")"
apt-get install -y nginx python3 curl docker.io >/dev/null

# dashboard
install -d /opt/lab /opt/homepage /opt/diun
install -m 755 collect.py /opt/lab/collect.py
install -m 644 index.html /opt/lab/index.html
[ -f /opt/lab/config.json ] || { install -m 644 config.example.json /opt/lab/config.json; echo "EDIT /opt/lab/config.json"; }
[ -f /opt/homepage/homepage.env ] || { install -m 600 /dev/null /opt/homepage/homepage.env
  printf '# read-only tokens, one per line\nHOMEPAGE_VAR_PVE1=user@pve!tokenid=SECRET\nHOMEPAGE_VAR_PIHOLE=app-password\n' > /opt/homepage/homepage.env; echo "EDIT /opt/homepage/homepage.env"; }
install -m 644 cron/lab-collect /etc/cron.d/lab-collect

# network map
install -d /opt/homepage/topology
install -m 755 topology/gen.py /opt/homepage/gen.py
install -m 644 topology/topology.html /opt/homepage/topology/index.html
[ -f /opt/homepage/topology-meta.json ] || { install -m 644 topology/topology-meta.example.json /opt/homepage/topology-meta.json; echo "EDIT /opt/homepage/topology-meta.json"; }
install -m 644 topology/topology-gen.service topology/topology-gen.timer /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now topology-gen.timer

# diun
install -m 755 diun/check.sh diun/flag.sh diun/notify.sh diun/run.sh /opt/diun/
[ -f /opt/diun/images.yml ] || install -m 644 diun/images.yml /opt/diun/images.yml
[ -f /opt/diun/diun.env ] || { install -m 600 diun/diun.env.example /opt/diun/diun.env; echo "EDIT /opt/diun/diun.env"; }
install -m 644 cron/diun-check cron/diun-flag /etc/cron.d/ 2>/dev/null || true

# nginx
install -m 644 nginx/home.conf /etc/nginx/sites-available/home.conf
install -m 644 nginx/home-proxy.inc /etc/nginx/home-proxy.inc
ln -sf /etc/nginx/sites-available/home.conf /etc/nginx/sites-enabled/home.conf
rm -f /etc/nginx/sites-enabled/default  # home.conf is the default_server; the stock site would conflict
cat <<'MSG'

Installed. Next:
  1. Edit /opt/homepage/homepage.env, /opt/diun/diun.env, /opt/diun/images.yml, /opt/lab/config.json (nodes, services, Kuma, Pi-holes), nginx/home.conf (your IPs),
     /opt/homepage/topology-meta.json (your nodes), and the ISP/GATEWAY/LAN lines in /opt/homepage/topology/index.html.
  2. Then: nginx -t && systemctl reload nginx   (open http://THIS-HOST-IP/ to see the dashboard)
  3. Start Diun:  TZ=America/Chicago /opt/diun/run.sh
  4. Add DNS: home.home -> this host (Pi-hole > Local DNS).
MSG
