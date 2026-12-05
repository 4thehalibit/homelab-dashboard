# Full setup guide

This walks through everything the dashboard needs, in order, with the exact commands. The short version is in the
README; use this when you are building it for real.

## What runs where

```
 Proxmox nodes (each)            Dashboard host (one small LXC)             Uptime Kuma (any host)
 ┌──────────────────┐            ┌─────────────────────────────┐            ┌────────────────────┐
 │ apt-pending      │──push────▶ │ collect.py  (every minute)  │──reads───▶ │ status page "updates"│
 │ homelab-update   │            │ topology gen.py (1 min)     │            │ push monitors       │
 │ (install-node.sh)│◀──API(RO)──│ nginx  (*.home names, page) │            └────────────────────┘
 └──────────────────┘            │ Diun in Docker (daily)  ────┼──push────▶ (Docker updates monitor)
 PBS, Pi-hole  ◀──API (read-only)│ install.sh                  │
                                 └─────────────────────────────┘
```

Everything the dashboard does to your systems is **read-only**. The only writes are the push messages to Kuma.

## 0. Before you start

- Proxmox VE nodes, and optionally Proxmox Backup Server (PBS), Pi-hole v6, and Uptime Kuma.
- A small Debian or Ubuntu host for the dashboard (an LXC with 1 GB RAM and 8 GB disk is plenty).
- You do not need all the optional parts. Delete what you don't have from `config.json` (no `pbs` entries means no PBS tile).

## 1. Create the read-only accounts

The dashboard needs one read-only login per system. Keep each secret out of git; they go in one root-only file in step 4.

### Proxmox VE (run on each node)

```bash
pveum user add homepage@pve --comment "dashboard read-only"
pveum acl modify / --users homepage@pve --roles PVEAuditor
pveum user token add homepage@pve homepage --privsep 0
```

The last command prints the token **secret once**. Copy it now. Nodes that are standalone (not clustered) each need their
own user and token, so repeat on every node. In a cluster you create it once and reuse the same secret for every node.

### Proxmox Backup Server (optional, run on the PBS host)

```bash
proxmox-backup-manager user create homepage@pbs --comment "dashboard read-only"
proxmox-backup-manager user generate-token homepage@pbs homepage     # prints the secret once
proxmox-backup-manager acl update / Audit --auth-id homepage@pbs
proxmox-backup-manager acl update / Audit --auth-id 'homepage@pbs!homepage'
```

### Pi-hole v6 (optional)

Pi-hole admin > Settings > Web interface / API > **Configure app password**. Copy the generated app password.
(The collector logs in, reads the stats and logs out again each time.)

## 2. Set up Uptime Kuma (optional but recommended)

Kuma is what tracks "OS updates pending" and "Docker updates available". If you skip Kuma, those two features stay empty;
everything else still works. Remove the `kuma` block from `config.json`.

1. **Create push monitors.** Add monitor > type **Push**. Make one per Proxmox node (name them `OS updates pve1`, ...) and
   one for Docker (`Docker updates`). Set **Heartbeat interval** to `90000` seconds (25 hours), because the jobs run daily.
   Kuma shows each monitor's **push URL** (`http://KUMA_IP/api/push/<token>?...`). Copy the part before the `?`.
2. **Create a status page** with the slug **`updates`** (Status Pages > New). Add all of those push monitors to it. The
   dashboard reads this page, and only monitors listed on it are visible to it.
3. **Find each monitor's ID**: open the monitor; the URL ends in `/dashboard/<id>`. You need the IDs of the per-node
   OS monitors, in the same order as your `nodes` in `config.json`.

A push monitor with status **down** means "updates are pending". That is intentional: it makes the tile and the alerts light up.

## 3. Install the dashboard host

On the dashboard host, as root:

```bash
git clone https://github.com/4thehalibit/homelab-dashboard && cd homelab-dashboard
./install.sh
```

## 4. Fill in the config

| File | What to put in it |
|---|---|
| `/opt/homepage/homepage.env` (root-only) | One line per secret, **no spaces or quotes needed**:<br>`HOMEPAGE_VAR_PVE1=<pve1 token secret>`<br>`HOMEPAGE_VAR_PVE2=...` (variable name = `HOMEPAGE_VAR_` + node name in capitals)<br>`HOMEPAGE_VAR_PBS1=<pbs token secret>`<br>`HOMEPAGE_VAR_PIHOLE=<pihole app password>` |
| `/opt/lab/config.json` | Your nodes (name to IP), PBS and Pi-hole entries, the Kuma URL and `os_monitor_ids`, the proxy guest, and the list of services (see `config.example.json`) |
| `/opt/homepage/topology-meta.json` | Nodes, guests, descriptions and traffic flows for the network map |
| `/opt/homepage/topology/index.html` | The `ISP`, `GATEWAY`, `LAN` line and the edge/switch boxes, to match your house |
| `/etc/nginx/sites-available/home.conf` | Your service backends (`kuma.home  http://...`). Then `nginx -t && systemctl reload nginx` |
| `/opt/diun/diun.env` | `DOCKER_PUSH` = the Docker push URL from step 2, `KUMA_STATUS_URL` = `http://KUMA_IP/api/status-page/heartbeat/updates` |
| `/opt/diun/images.yml` | One line per Docker image you run, pinned to the version you run now |

The token user name in the collector is `homepage@pve!homepage`. If you picked different names in step 1, change them
in `collect.py` and `topology/gen.py` (look for `homepage@`), or set `PVE_TOKEN_ID` for the map generator.

Start Diun and run the first collection by hand:

```bash
TZ=Your/Timezone /opt/diun/run.sh
python3 /opt/lab/collect.py && head -c 300 /opt/lab/data.json
```

## 5. Install the reporters on each Proxmox node

On **every Proxmox node** (copy or clone the repo there), as root:

```bash
./install-node.sh                 # daily "OS updates pending" report only
./install-node.sh 101 102         # ...plus weekly apt upgrades of containers 101 and 102 (Sundays 04:45)
```

Then edit `/etc/default/apt-pending` and set `PUSH=` to that node's **OS updates** push URL (without the `?...` part).
For the weekly updater, edit `/etc/default/homelab-update`: `PUSH_NODE=` is a push monitor that goes down if an update fails.
Test without sending anything:

```bash
DRY=1 /usr/local/sbin/apt-pending     # prints what it would report
```

The weekly updater upgrades the packages inside the containers you list, nothing else. Docker images are left alone
(Diun tells you about them; you update those yourself).

## 6. DNS names (Pi-hole)

All the `*.home` names point at the **dashboard host**, and nginx forwards each to the right service.
In Pi-hole: Settings > **Local DNS Records**. Add one record per name, all with the dashboard host's IP:

`home.home`, `kuma.home`, `pve1.home`, ... (one for every name in `nginx/home.conf`)

Other DNS servers work the same way. You can also skip names entirely and open `http://<dashboard-ip>/`.

## 7. Check that it works

- `http://<dashboard-ip>/` shows your hosts with CPU, memory and disk, and your services as Up.
- `http://<dashboard-ip>/topology/` shows your nodes and guests.
- If a tile is red or "unreachable": run `python3 /opt/lab/collect.py` and check `config.json` addresses and the token secret.
  A wrong or missing token shows that node as unreachable. It does not crash the page.
- OS update state says "unknown" until each node has reported once. Run `/usr/local/sbin/apt-pending` on a node
  to force the first report, and make sure the monitor is on the `updates` status page.
- The dashboard says when its data is stale (if cron stops, the page says so).

## Optional extras

- **Telegram bot**: [telegram.md](telegram.md).
- **Network map**: always installed; edit `topology-meta.json` to describe your guests.

## What is specific to the original lab

These parts assume the author's layout. They work, but read and adapt them before trusting them elsewhere:
the Telegram tap-to-update actions (`hostscripts/tg-action`), the example service entries in `nginx/home.conf` and
`config.example.json`, and the Diun image list.
