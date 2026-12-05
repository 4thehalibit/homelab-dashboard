# Telegram bot setup (optional)

The bot lets you check your lab from your phone and, if you choose, update things with a tap.

| Level | What you get | Effort |
|---|---|---|
| 1. Read-only | `/status` `/updates` `/backups` `/hosts` `/ping` `/help` with tap buttons, plus the monthly update digest | 15 minutes |
| 2. Tap-to-update | Update a Docker app, `apt dist-upgrade` a host, or reboot a host, each behind a Yes/Cancel button | An hour, and you must adapt it to your lab |
| 3. Automatic updates | The bot updates apps by itself on Sunday mornings | Off by default. Read the warning below first |

Start with level 1. Level 2 and 3 are the author's own lab automation. They work there, but they assume
his container IDs, paths and backup storage, so read the scripts before you trust them.

## How it stays safe

- **No secret in this repo or on disk.** The bot reads the bot token and chat id from the Telegram notification
  you set up in Uptime Kuma, at startup, read-only.
- **Only your chat is answered.** Messages from any other chat are ignored.
- **Nothing listens on the network.** The bot only makes outbound calls to Telegram (long polling).
- **No shell from chat text.** Level 2 actions go over SSH using a key that can run exactly one script
  (`tg-action`, a fixed list of actions), not a shell.

## Level 1: read-only (do this first)

You need Uptime Kuma and the dashboard from this repo already working.

### 1. Make a bot

1. In Telegram, open a chat with **@BotFather** and send `/newbot`. Pick a name and a username ending in `bot`.
2. BotFather replies with a **token** (looks like `123456789:AA...`). Keep it private. Anyone with it controls your bot.
3. Open a chat with your new bot and send it any message (for example `hi`). It can't message you until you do.

### 2. Find your chat id

Open this in a browser, with your token in place of `TOKEN`:

`https://api.telegram.org/botTOKEN/getUpdates`

Look for `"chat":{"id":123456789,...}`. That number is your chat id. Don't paste the URL or token anywhere public.

### 3. Add it to Uptime Kuma

1. Kuma > Settings > Notifications > **Setup Notification**.
2. Type **Telegram**. Paste the bot token and the chat id. Click **Test**: you should get a message.
3. Save and leave it **active**. (You don't have to attach it to every monitor, but it's what makes alerts reach you.)

### 4. Install the bot

Run it on the **same machine as Kuma**, because it reads Kuma's database file. Needs Python 3.9 or newer.

```bash
install -m 755 hostscripts/tg-bot /usr/local/sbin/tg-bot
install -m 644 hostscripts/tg-bot.service /etc/systemd/system/tg-bot.service
```

Edit `/etc/systemd/system/tg-bot.service` and uncomment and set the `Environment=` lines you need:

| Variable | Meaning | Default |
|---|---|---|
| `TG_DASH` | URL of your dashboard data: `http://<dashboard-ip>/lab/data.json` | the author's IP, **change it** |
| `TG_KUMA_DB` | Path to Kuma's `kuma.db` (for Docker: find it with `docker volume inspect`) | author's Docker volume path |
| `TG_HOSTS` | Your Proxmox nodes as JSON, `{"pve1": "192.168.1.11"}` | the author's, **change it** |
| `TG_TZ` | Your time zone, e.g. `America/New_York` | `America/Chicago` |

Test it without touching Telegram, then start it:

```bash
python3 /usr/local/sbin/tg-bot --selftest      # prints every reply it would send
systemctl daemon-reload && systemctl enable --now tg-bot
journalctl -u tg-bot -f                         # watch it start
```

You should get "Home lab bot is online" in Telegram. Send `/status`.

If `--selftest` can't find the Kuma database, check `TG_KUMA_DB`. If it says "no active Telegram notification
in Kuma", step 3 isn't saved or isn't active.

### Monthly update digest (optional)

`hostscripts/update-digest` messages you when updates are due, using the same Kuma Telegram notification.
Copy it into the Kuma container and add a cron line like the one in `cron/update-digest`. It sends nothing when
everything is current. It refers to Kuma push monitors by id, so change the ids to yours.

## Level 2: tap-to-update (advanced, adapt first)

The action scripts assume this layout. If yours differs, change the tables before use:

- Proxmox nodes with LXC containers, one app per container, deployed with `docker compose` in `/opt/<app>/compose.yml`.
- Before each Docker update the script takes a **backup of that container** with `vzdump` to a storage called `pbs`.
- After the update it waits for the container to be healthy and **rolls back** if it isn't.

### What to edit

1. **`hostscripts/tg-action`**: the `APPS=` table. Each line is
   `app:node:CT-id:dir:container:image:diun-image:kind:wait`. Replace the author's apps with yours.
   Also the `pin` action points at the author's Diun container (`pve4`, CT 1055). Change or remove it.
2. **`hostscripts/tg-bot`**: the `APPS`, `APP_HOST`, `UKEY` dictionaries near the top of the actions section, and
   the `run_action("pve4", ...)` calls for pinning, to match.
3. Read `tg-action` completely. It can restart containers, upgrade packages and reboot a host. Know what it allows.

### Create the restricted SSH key

On the machine running the bot:

```bash
ssh-keygen -t ed25519 -f /root/.ssh/tg_action -N ""
cat /root/.ssh/tg_action.pub
```

On **each Proxmox node**, install the script and allow that key to run only it:

```bash
install -m 755 tg-action /usr/local/sbin/tg-action
# add ONE line to /root/.ssh/authorized_keys (paste your public key at the end):
command="/usr/local/sbin/tg-action",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty ssh-ed25519 AAAA... tg-action
```

Test from the bot machine. This is read-only and should print a `RESULT ok ...` line:

```bash
ssh -i /root/.ssh/tg_action root@<node-ip> status
```

Any command you pass is ignored except the fixed actions (`docker-update`, `pin`, `apt-upgrade`, `reboot`,
`status`). Try an unknown one and confirm you get `RESULT fail unknown action`.

Then in Telegram: `/updates` shows tap buttons for each pending update. Try the least important app first.

## Level 3: automatic updates (off by default)

If you set `Environment=TG_AUTO=1` the bot updates pending Docker apps and hosts by itself on **Sunday at
07:15** in your `TG_TZ` time zone, and messages you the result. Only turn this on after you've watched level 2
work by hand several times. Even then an update can break an app. The pre-update backup and automatic rollback
help but are not a guarantee. Leave it off if you aren't sure.

## Troubleshooting

- **No reply to commands:** `journalctl -u tg-bot`. Wrong token or chat id in Kuma is the usual cause. Did you send your bot a first message?
- **Empty or wrong replies:** `TG_DASH` points at the wrong place. Open that URL in a browser.
- **Replies show the author's hosts:** you didn't set `TG_HOSTS`.
- **Buttons do nothing at level 2:** run the `ssh -i ... status` test from the bot machine.
