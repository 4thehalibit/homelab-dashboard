# homelab-dashboard

A small, dependency-free dashboard for a Proxmox homelab, served on your LAN (by IP, or at a name like `home.<your-domain>`).
One static page, one collector script, nginx short names (`kuma.<your-domain>`, `pve1.<your-domain>`, ...).
Python 3 stdlib and bash only. Read-only against everything it monitors.

## What's in it

| Path | What it does |
|---|---|
| `collect.py` | Runs every minute (cron), writes `/opt/lab/data.json`: Proxmox nodes and guests, PBS backups, Pi-hole stats, Uptime Kuma status, HTTP and ping checks |
| `index.html` | The page. Reads `data.json`, tells you when the data is stale |
| `nginx/home.conf` | `<name>.<your-domain>` short names mapped to your services, LAN-only |
| `topology/` | The network map page: `gen.py` reads Proxmox every minute (systemd timer) into `data.json`; `topology.html` draws nodes, guests, traffic flows. Describe yours in `topology-meta.json` |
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

**Step-by-step setup (bot, chat id, Kuma, SSH key, safety notes): [docs/telegram.md](docs/telegram.md).**
Start with the read-only commands. The tap-to-update actions and automatic updates are the author's own lab
automation and need adapting; automatic updates are **off by default**.

## What it looks like

Sample data on a clean install (screenshot taken on a fresh LXC; numbers are made up):

![dashboard](docs/dashboard.jpg)

Docker apps with updates (from Diun) get an amber badge on their tile and a line in the attention list:

![diun update badges](docs/diun-updates.jpg)

Right after `install.sh`, before you add your own IPs and tokens, everything shows as unreachable (`docs/fresh-install.jpg`). That is expected: the example config points at addresses that don't exist.

## The network map

![network map](docs/network-map.jpg)

Live from Proxmox (green dots = running). Set your nodes, guests and "how traffic moves" flows in
`/opt/homepage/topology-meta.json` (start from `topology/topology-meta.example.json`). The edge/server-room
boxes at the top are hand-placed SVG in `topology.html`: edit the `ISP/GATEWAY/LAN` line and the boxes to match your house.
The amber "Internet-facing" box shows on the node running a guest named `proxy`; delete it if you have none.

## Install

**Building this for real? Follow [docs/setup.md](docs/setup.md)**: it covers creating the read-only accounts, Kuma, the Proxmox node scripts, and DNS, with exact commands. The steps below are the short version for the dashboard host only.

On a small Debian/Ubuntu host or LXC on your LAN, as root:

```
git clone https://github.com/4thehalibit/homelab-dashboard && cd homelab-dashboard
./install.sh
```

It installs nginx, python3 and Docker, copies the files into `/opt/lab`, `/opt/diun` and `/etc/nginx`, and creates
**example** env files. It never overwrites an existing config. Then fill in:

1. `/opt/homepage/homepage.env` (root-only): `HOMEPAGE_VAR_PVE1..4`, `HOMEPAGE_VAR_PBS1..2`, `HOMEPAGE_VAR_PIHOLE`.
   Use a Proxmox **PVEAuditor** token and a PBS **Audit** token, never admin.
2. `/opt/lab/config.json`: just your Proxmox nodes (name to IP). Every guest on them is **discovered automatically** (tile, IP, status, and a `<guest-name>.<your-domain>` name); Kuma, PBS and Pi-hole entries are optional. Start from `config.example.json`. Services on a non-80 port go in `/opt/lab/names.json`.
3. Edit `/opt/homepage/topology-meta.json` and the `ISP/GATEWAY/LAN` line in `/opt/homepage/topology/index.html`.
4. Pick your DNS domain (`"domain"` in `config.json`; any suffix works, default `home`) and point the names at the host (Pi-hole: Local DNS records). `python3 /opt/lab/gen-names.py --dns` prints the list.

### Diun (Docker update watcher), optional

Diun checks your Docker images daily. `check.sh` compares what Diun found with the versions you pinned in
`/opt/diun/images.yml` and pushes the result to a Kuma push monitor. `flag.sh` mirrors that into a dot on the dashboard.

1. In Kuma, create a **Push** monitor (e.g. "Docker updates") and add it to a status page.
2. Edit `/opt/diun/diun.env` (see `diun/diun.env.example`): the push URL and the status page URL.
3. List your images in `/opt/diun/images.yml`, pinned to the versions you run now.
4. `TZ=Your/Zone /opt/diun/run.sh` starts Diun. After you upgrade an app, change its pin and the alert clears.

## Make it yours

- Example IPs in the docs and `config.example.json` are placeholders. Your nodes' IPs are the only addresses you must enter; guests are found for you.
- `config.json` can also rename or describe a tile (`services`), hide guests (`ignore`), and list PBS, Pi-hole and Kuma.
- Access is restricted to the dashboard host's own subnet (`/etc/nginx/home-allow.conf`, written at install). Add Tailscale's `100.64.0.0/10` there if you use it. Keep it LAN-only. Do not expose this to the internet.
- Proxmox and PBS use self-signed certs here, so `collect.py` skips TLS verification. Pin your CA if you care.

## Known limitations

Read these before you rely on it.

- **Tested on:** Proxmox VE 9 (Debian 13) with standalone nodes, Proxmox Backup Server, Pi-hole v6 and Uptime Kuma 2.x.
  A clean install with real read-only tokens works end to end. **Clustered Proxmox** is covered only by a unit test
  (each node's guests are filtered by node); it has not been run on a real cluster.
- **Python 3.9 or newer** on the dashboard host (compiled and self-tested on 3.9; run on 3.13).
- **Guest IPs come from Proxmox's config.** Only guests with a **static IP** (LXC `net0`, VM cloud-init `ipconfig0`) get an IP,
  a ping check and a `<name>.<your-domain>` entry. DHCP guests still appear (running or stopped) but without an address or link.
  The VM guest agent is not used.
- **Services on a non-80 port** (Jellyfin `:8096`, Proxmox `:8006`, ...) need an entry in `/opt/lab/names.json`.
- **Only the first PBS datastore** is shown per backup server. **Pi-hole v5** is not supported (v6 API only).
- **No login on the dashboard.** Access is limited to the host's own subnet (nginx `allow`). Do not expose it to the internet.
- **OS and Docker update tracking needs Uptime Kuma.** Without Kuma those tiles stay empty; the rest works.
- **Telegram tap-to-update and the weekly container updater are the author's lab automation** (his container layout,
  backup storage and paths). Read and adapt them first. Automatic updates are off by default. Nobody else has run them yet.
- **The network map's edge section** (ISP, router, switch) is hand-edited SVG; it is not discovered.
- IPv4 only. Debian/Ubuntu-based Proxmox hosts and containers only.

## Status

Extracted from a private homelab repo and run clean on a fresh container against a real 4-node Proxmox lab. Beta: it works for the author and the clean-install path is tested, but expect rough edges, and see the limitations above.
