# homelab-dashboard

A small, dependency-free dashboard for a Proxmox homelab, served at `home.home` on your LAN.
One static page, one collector script, nginx short names (`kuma.home`, `pve1.home`, ...).
Python 3 stdlib and bash only. Read-only against everything it monitors.

## What's in it

| Path | What it does |
|---|---|
| `collect.py` | Runs every minute (cron), writes `/opt/lab/data.json`: Proxmox nodes and guests, PBS backups, Pi-hole stats, Uptime Kuma status, HTTP and ping checks |
| `index.html` | The page. Reads `data.json`, tells you when the data is stale |
| `nginx/home.conf` | `*.home` short names mapped to your services, LAN-only |
| `diun/` | **Optional.** Daily Docker image update watcher (Diun) plus flags the dashboard shows |
| `hostscripts/homelab-update` | **Optional.** Weekly container updates, reports to Kuma push monitors |
| `hostscripts/apt-pending`, `cron/` | **Optional.** OS update counts per node, cron schedules |

## Optional: Uptime Kuma

The dashboard reads Kuma's public status page (`/api/status-page/heartbeat/updates`) and uses Kuma
**push monitors** for update state (Docker images and each PVE node's OS). Without Kuma, delete the
Kuma lines in `collect.py` and the push calls in `homelab-update`.

1. Run Kuma, make a status page, and set the URL in `collect.py`.
2. Create push monitors for each thing you want to track, and put their push URLs in `/etc/default/homelab-update` as `PUSH_<CTID>=<url>` (see the header of `hostscripts/homelab-update`).
3. `collect.py` and `update-digest` refer to monitors by **ID** (for example 32-36). Change the IDs to yours.

## Optional: Telegram

Two pieces, both reuse the Telegram notification you already set up in Kuma, so **no bot token is
stored in this repo or copied anywhere**:

- `hostscripts/update-digest`: monthly message listing what needs updating. Sends nothing when all is current.
- `hostscripts/tg-bot` + `tg-bot.service`: a helper bot with a menu (status, update an app, apt upgrade, reboot).
  It acts through `hostscripts/tg-action`, installed on each node as the **forced command** of a dedicated SSH key,
  so that key can run nothing else. It replies only to your chat id.

Setup: in Kuma, Settings > Notifications > add **Telegram** (bot token from @BotFather, your chat id) and leave
it active. Then install `tg-bot` and `tg-bot.service`, and `tg-action` on the nodes. Read `tg-action` before you
install it. It can reboot hosts and redeploy containers, so you should know exactly what it allows.

## Install (short version)

On a Debian container on your LAN (this was built on an LXC with nginx):

1. `apt install nginx python3`
2. Copy `collect.py` and `index.html` to `/opt/lab/`, add `cron/lab-collect` to `/etc/cron.d/`.
3. Create `/opt/homepage/homepage.env` (root-only) with read-only tokens. Names used: `HOMEPAGE_VAR_PVE1..4`, `HOMEPAGE_VAR_PBS1..2`, `HOMEPAGE_VAR_PIHOLE`.
   Use a Proxmox **PVEAuditor** token and a PBS **Audit** token, never admin.
4. Copy `nginx/home.conf` to `/etc/nginx/sites-enabled/`, edit the backends, `nginx -t && systemctl reload nginx`.
5. Point `home.home` and the other `*.home` names at the container (Pi-hole: Local DNS records).

## Make it yours

- IPs in the examples use `192.168.7.x` and the LAN range `192.168.4.0/22`. Replace them (`grep -rn 192.168 .`).
- `collect.py` has the service list (name, URL, node, container id). Edit it.
- The `allow` line in `nginx/home.conf` restricts access to your LAN (and Tailscale's `100.64.0.0/10`). Keep it LAN-only. Do not expose this to the internet.
- Proxmox and PBS use self-signed certs here, so `collect.py` skips TLS verification. Pin your CA if you care.

## Status

Extracted from a private homelab repo. Works for the author; expect to edit hardcoded IPs, container IDs and Kuma monitor IDs.
