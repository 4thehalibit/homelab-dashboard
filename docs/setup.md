# Full setup guide

This walks through everything the dashboard needs, in order, with the exact commands. The short version is in the
README; use this when you are building it for real.

## What runs where

```
 Proxmox nodes (each)            Dashboard host (one small LXC)             Uptime Kuma (any host)
 ┌──────────────────┐            ┌─────────────────────────────┐            ┌────────────────────┐
 │ apt-pending      │──push────▶ │ collect.py  (every minute)  │──reads───▶ │ status page "updates"│
 │ homelab-update   │            │ topology gen.py (1 min)     │            │ push monitors       │
 │ (install-node.sh)│◀──API(RO)──│ nginx  (<name>.<domain>, page) │            └────────────────────┘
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

(The screenshots below are from a throwaway Kuma 2.5.12 install made to test these steps.)

### 2a. Create the push monitors

Add New Monitor, set **Monitor Type** to **Push**, give it a **Friendly Name**, and set **Heartbeat Interval** to
`90000` seconds (25 hours), because the update jobs run once a day. Kuma shows the monitor's **Push URL**. Make one
monitor per Proxmox node (`OS updates pve1`, `OS updates pve2`, ...) and one for Docker (`Docker updates`).

![Add a push monitor](kuma-1-push-monitor.jpg)

After saving, the monitor's page shows its **ID** next to the name (`#3` here) and its full push URL. Copy the push URL
**without** the `?status=up&msg=OK&ping=` part into `/etc/default/apt-pending` on that node (step 5), or `DOCKER_PUSH`
in `/opt/diun/diun.env` for the Docker monitor.

![A saved monitor: its ID and push URL](kuma-2-monitor-id.jpg)

### 2b. Create the status page

Status Pages > New. Name it anything, but the **slug must be `updates`**. The dashboard reads
`/api/status-page/heartbeat/updates`.

![New status page with slug updates](kuma-3-status-page.jpg)

In the editor, use **Add a monitor** to add every push monitor you just made, then **Save**. Only monitors on this
page are visible to the dashboard.

![Status page editor with the three monitors added](kuma-4-status-page-monitors.jpg)

### 2c. Tell the dashboard the monitor IDs

Each monitor's ID is the number shown on its page (`#1`, `#2`, ...) and in its URL (`/dashboard/1`). You can confirm
what the dashboard will see with:

```bash
curl -s http://KUMA_IP/api/status-page/heartbeat/updates | python3 -c "import sys,json;print(sorted(json.load(sys.stdin)['heartbeatList']))"
```

In the example above the monitors were created in the order pve1, Docker, pve2, so their IDs are 1, 2 and 3, and
`config.json` gets `"os_monitor_ids": [1, 3]` (the OS monitors, **in the same order as your `nodes`**).

A push monitor with status **down** means "updates are pending". That is intentional: it makes the tile and alerts light up.

## 3. Install the dashboard host

On the dashboard host, as root:

```bash
git clone https://github.com/4thehalibit/homelab-dashboard && cd homelab-dashboard
./install.sh
```

## 4. Fill in the config

You do **not** have to list your servers. Every Proxmox guest (containers and VMs) is found automatically, with its
name, IP, status, CPU and memory, and gets a tile on the dashboard and a `<guest-name>.<domain>` name. What you configure:

| File | What to put in it |
|---|---|
| `/opt/homepage/homepage.env` (root-only) | One line per secret, **no spaces or quotes needed**:<br>`HOMEPAGE_VAR_PVE1=<pve1 token secret>`<br>`HOMEPAGE_VAR_PVE2=...` (variable name = `HOMEPAGE_VAR_` + node name in capitals)<br>`HOMEPAGE_VAR_PBS1=<pbs token secret>`<br>`HOMEPAGE_VAR_PIHOLE=<pihole app password>` |
| `/opt/lab/config.json` | **Required:** your Proxmox nodes (name to IP). **Optional:** `domain` (your DNS suffix, default `home`) and `dashboard_name` (the dashboard is `<dashboard_name>.<domain>`, default `home`), `pbs` and `pihole` entries, the Kuma URL and `os_monitor_ids`, the `proxy` guest, `services` (to give a tile a nicer name, description, link or health URL; guests listed here are not repeated in the automatic group), and `ignore` (guest names or ids to hide). See `config.example.json` |
| `/opt/lab/names.json` | Only for services that are not on port 80 or not plain http. Example: `{"jellyfin": "http://192.168.1.54:8096", "pbs": "https://192.168.1.41:8007"}` |
| `/opt/homepage/topology-meta.json` | Notes for the network map: your nodes (machine, storage, switch port), a description per guest, and the traffic flows |
| `/opt/homepage/topology/index.html` | The `ISP`, `GATEWAY`, `LAN` line and the edge/switch boxes, to match your house |
| `/opt/diun/diun.env` | `DOCKER_PUSH` = the Docker push URL from step 2, `KUMA_STATUS_URL` = `http://KUMA_IP/api/status-page/heartbeat/updates` |
| `/opt/diun/images.yml` | One line per Docker image you run, pinned to the version you run now |

LAN access is limited to the dashboard host's own subnet, detected at install time (`/etc/nginx/home-allow.conf`; add
more `allow` lines there, for example Tailscale's `100.64.0.0/10`).

If you named the Proxmox or PBS user or token something other than `homepage` / `homepage@pve!homepage` /
`homepage@pbs!homepage`, add the full token ids to `/opt/homepage/homepage.env`:

```
PVE_TOKEN_ID=youruser@pve!yourtoken
PBS_TOKEN_ID=youruser@pbs!yourtoken
```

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

**Choose a domain.** The names are `<guest-name>.<domain>`. You can use any suffix your DNS will answer for: a name you own
(`lab.example.com`), `home.arpa` (the standard for home networks, RFC 8375), or something like `home` or `lab`. Set it in
`/opt/lab/config.json`:

```json
"domain": "home.arpa",
"dashboard_name": "dash"
```

The dashboard itself is then `dash.home.arpa`. Every guest becomes `<guest-name>.home.arpa` and every node `<node>.home.arpa`.
(Defaults are `domain: "home"` and `dashboard_name: "home"`. The dashboard also answers on the host's raw IP and on any name
nginx has no entry for.)

All names point at the **dashboard host**, and nginx forwards each to the right place (regenerated every 5 minutes from
what Proxmox reports). Print the names to add:

```bash
python3 /opt/lab/gen-names.py --dns
```

In Pi-hole: Settings > **Local DNS Records**. Add one record per name, each with the dashboard host's IP. Other DNS servers work
the same way. You can also skip names entirely and open `http://<dashboard-ip>/`.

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
