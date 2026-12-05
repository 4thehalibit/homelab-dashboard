#!/bin/bash
# Installs the dashboard + Diun watcher on THIS Debian/Ubuntu host (run as root, e.g. in a small LXC).
# Safe to rerun. Does not touch secrets: it creates example env files for you to fill in.
set -euo pipefail
cd "$(dirname "$0")"
apt-get install -y nginx python3 curl docker.io iputils-ping >/dev/null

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

# nginx: <guest-name>.<domain> for every Proxmox guest (generated), restricted to this host's own LAN
install -m 644 nginx/home.conf /etc/nginx/sites-available/home.conf
install -m 644 nginx/home-proxy.inc /etc/nginx/home-proxy.inc
install -m 755 nginx/gen-names.py /opt/lab/gen-names.py
[ -f /opt/lab/names.json ] || echo '{}' > /opt/lab/names.json
[ -f /etc/nginx/home-allow.conf ] || python3 -c 'import ipaddress,subprocess;[print("allow %s;" % ipaddress.ip_interface(l[3]).network) for l in (x.split() for x in subprocess.run(["ip","-o","-4","addr","show","scope","global"],capture_output=True,text=True).stdout.splitlines()) if not l[1].startswith(("docker","br-","veth"))]' > /etc/nginx/home-allow.conf
touch /etc/nginx/home-names.conf
ln -sf /etc/nginx/sites-available/home.conf /etc/nginx/sites-enabled/home.conf
rm -f /etc/nginx/sites-enabled/default  # home.conf is the default_server; the stock site would conflict
nginx -t && systemctl reload nginx
# first collection + names (they also run from cron every minute / 5 minutes)
python3 /opt/lab/collect.py >/dev/null 2>&1 && python3 /opt/lab/gen-names.py || true

cat <<'MSG'

Installed. LAN access is limited to this host's own subnet (see /etc/nginx/home-allow.conf).
Next:
  1. Put your read-only secrets in /opt/homepage/homepage.env and your Proxmox node IPs in /opt/lab/config.json
     (every Proxmox guest is then discovered automatically; everything else in config.json is optional).
     Also: /opt/diun/diun.env, /opt/diun/images.yml, /opt/homepage/topology-meta.json, and the ISP/GATEWAY/LAN
     lines in /opt/homepage/topology/index.html.
  2. Open http://THIS-HOST-IP/ . Guests appear within a minute.
  3. Start Diun:  TZ=America/Chicago /opt/diun/run.sh
  4. Names: every guest is reachable as <guest-name>.<domain> ("domain" in /opt/lab/config.json, default home). Add them in your DNS (all pointing at this host):
       python3 /opt/lab/gen-names.py --dns
     Services on a non-default port (e.g. Jellyfin :8096) go in /opt/lab/names.json.
MSG
