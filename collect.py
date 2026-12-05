#!/usr/bin/env python3
"""Collect live data for the home dashboard -> /opt/lab/data.json.
Runs on CT 1055 from /etc/cron.d/lab-collect every minute. Read-only against everything:
Proxmox (PVEAuditor token), PBS (Audit token), Pi-hole (app password, session closed after use),
Uptime Kuma public status page, plus plain HTTP/ping checks. Tokens come from /opt/homepage/homepage.env
and never reach the browser. If this script dies, data.json goes stale and the page says so."""
import concurrent.futures as cf
import json, os, re, ssl, subprocess, time, urllib.error, urllib.request

OUT = os.environ.get("LAB_OUT", "/opt/lab/data.json")
CTX = ssl.create_default_context()
CTX.check_hostname = False  # Proxmox and PBS use self-signed certs on this LAN
CTX.verify_mode = ssl.CERT_NONE
NOW = int(time.time())

CFG = json.load(open(os.environ.get("LAB_CONFIG", "/opt/lab/config.json")))  # your nodes, services, Kuma, Pi-holes (see config.example.json)

E = {}
for _l in open(os.environ.get("LAB_ENV", "/opt/homepage/homepage.env")):
    if "=" in _l and not _l.startswith("#"):
        _k, _v = _l.rstrip("\n").split("=", 1)
        E[_k] = _v.strip("\"'")


def http(url, headers=None, method="GET", body=None, timeout=6):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:
        return 0, b""


def jdata(url, headers):
    code, body = http(url, headers)
    if code != 200:
        raise RuntimeError(f"{url} -> {code}")
    return json.loads(body)["data"]


# ---------- Proxmox hosts ----------
# Display names for Proxmox storage IDs (the IDs themselves stay as they are: mounts and bind mounts use them)
LABELS = CFG.get("storage_labels", {})
PROXY_NODE, PROXY_VMID = (CFG["proxy"]["node"], CFG["proxy"]["vmid"]) if CFG.get("proxy") else (None, 0)  # the one internet-facing guest
NODES = CFG["nodes"]


def kver(s):
    m = re.match(r"(\d+(?:\.\d+)*)-(\d+)", s)
    return tuple(int(x) for x in m.group(1).split(".")) + (int(m.group(2)),) if m else ()


def guest_ip(base, node_name, g, hdr):
    """Static IP of a guest from its Proxmox config (LXC net0, VM ipconfig0). None for DHCP or unknown."""
    kind = g.get("type", "lxc")
    try:
        cfg = jdata(f"{base}/nodes/{node_name}/{kind}/{g['vmid']}/config", hdr)
        m = re.search(r"ip=(\d+\.\d+\.\d+\.\d+)", cfg.get("net0", "") if kind == "lxc" else cfg.get("ipconfig0", ""))
        return m.group(1) if m else None
    except Exception:
        return None


def node(name):
    ip = NODES[name]
    hdr = {"Authorization": f"PVEAPIToken={E.get('PVE_TOKEN_ID', 'homepage@pve!homepage')}={E.get('HOMEPAGE_VAR_' + name.upper(), '')}"}
    base = f"https://{ip}:8006/api2/json"
    h = {"name": name, "ok": False, "guests": [], "storage": [], "link": f"https://{ip}:8006/"}
    try:
        st = jdata(f"{base}/nodes/{name}/status", hdr)
        h.update(ok=True, cpu=round(st["cpu"] * 100, 1), load=float(st["loadavg"][0]), cores=st["cpuinfo"]["cpus"],
                 mem_used=st["memory"]["used"], mem_total=st["memory"]["total"],
                 root_used=st["rootfs"]["used"], root_total=st["rootfs"]["total"], uptime=st["uptime"],
                 kernel=st["current-kernel"]["release"], pve=(re.search(r"/([\d.]+)/", st["pveversion"]) or [0, ""])[1])
    except Exception:
        return h
    try:
        for g in jdata(f"{base}/cluster/resources?type=vm", hdr):
            if g.get("node", name) != name:  # in a cluster every node reports all guests; keep only this node's
                continue
            h["guests"].append({"vmid": g["vmid"], "name": g.get("name", str(g["vmid"])), "type": g.get("type", "lxc"), "ip": guest_ip(base, name, g, hdr), "status": g["status"], "cpu": round(g.get("cpu", 0) * 100, 1),
                                "mem": g.get("mem", 0), "maxmem": g.get("maxmem", 0), "uptime": g.get("uptime", 0)})
    except Exception:
        pass
    try:
        for s in jdata(f"{base}/nodes/{name}/storage", hdr):
            if s.get("active") and s.get("total") and s["type"] in ("dir", "lvmthin", "lvm", "zfspool") and s["storage"] != "local":
                h["storage"].append({"name": LABELS.get(s["storage"], s["storage"]), "used": s["used"], "total": s["total"]})
    except Exception:
        pass
    try:
        h["fw_dc"] = bool(jdata(f"{base}/cluster/firewall/options", hdr).get("enable"))
    except Exception:
        h["fw_dc"] = None
    if name == PROXY_NODE:
        try:
            o = jdata(f"{base}/nodes/{name}/lxc/{PROXY_VMID}/firewall/options", hdr)
            r = jdata(f"{base}/nodes/{name}/lxc/{PROXY_VMID}/firewall/rules", hdr)
            h["proxy_fw"] = {"enabled": bool(o.get("enable")), "rules": len(r)}
        except Exception:
            h["proxy_fw"] = None
    try:
        newest = max((kver(m.group(1)) for p in jdata(f"{base}/nodes/{name}/apt/versions", hdr)
                      if (p.get("OldVersion") or p.get("CurrentState") == "Installed")
                      for m in [re.match(r"proxmox-kernel-(\d+\.\d+\.\d+-\d+)-pve", p["Package"])] if m), default=())
        h["kernel_installed"] = ".".join(map(str, newest[:-1])) + "-" + str(newest[-1]) if newest else ""
        h["reboot"] = bool(newest) and newest > kver(h["kernel"])
    except Exception:
        h["reboot"] = None
    return h


# ---------- Proxmox Backup Server ----------
def pbs(label, ip, secret):
    hdr = {"Authorization": f"PBSAPIToken={E.get('PBS_TOKEN_ID', 'homepage@pbs!homepage')}:{E.get(secret, '')}"}
    base = f"https://{ip}:8007/api2/json"
    r = {"name": label, "ok": False, "link": f"https://{ip}:8007/"}
    try:
        ds = jdata(f"{base}/status/datastore-usage", hdr)[0]
        r.update(ok=True, store=ds["store"], used=ds["used"], total=ds["total"])
        full = ds.get("estimated-full-date")
        if full and full - NOW < 3 * 365 * 86400:
            r["full_in_days"] = max(0, (full - NOW) // 86400)
        tasks = jdata(f"{base}/nodes/localhost/tasks?limit=200&since={NOW - 36 * 3600}", hdr)
        good = [t for t in tasks if t["worker_type"] in ("backup", "syncjob") and t.get("status") == "OK" and t.get("endtime")]
        r["last_ok"] = max((t["endtime"] for t in good), default=0)
        bad = {}
        for t in tasks:
            s = t.get("status") or ""
            if s and s != "OK" and t.get("starttime", 0) > NOW - 86400:
                kind = "error" if s.startswith("ERROR") or s.startswith("unexpected") else "warning"
                bad[(t["worker_type"], kind)] = bad.get((t["worker_type"], kind), 0) + 1
        r["problems"] = [{"job": k[0], "kind": k[1], "count": v} for k, v in bad.items()]
    except Exception:
        pass
    return r


# ---------- Pi-hole ----------
def pihole(label, ip):
    r = {"name": label, "ok": False, "link": f"http://{ip}/admin/"}
    code, body = http(f"http://{ip}/api/auth", method="POST", body=json.dumps({"password": E.get("HOMEPAGE_VAR_PIHOLE", "")}).encode())
    if code != 200:
        return r
    sid = json.loads(body)["session"]["sid"]
    try:
        code, body = http(f"http://{ip}/api/stats/summary", {"sid": sid})
        d = json.loads(body)
        r.update(ok=True, queries=d["queries"]["total"], blocked=d["queries"]["blocked"], percent=round(d["queries"]["percent_blocked"], 1),
                 domains=d["gravity"]["domains_being_blocked"], gravity_age=NOW - d["gravity"]["last_update"],
                 clients=d["clients"]["active"], clients_total=d["clients"]["total"])
    except Exception:
        pass
    finally:
        http(f"http://{ip}/api/auth", {"sid": sid}, method="DELETE")
    return r


# ---------- Services ----------
# (group, name, note, link, check url or None, node, vmid, update key, on_demand)
SERVICES = [tuple(x) for x in CFG.get("services", [])]


def pinned_versions():
    """Versions we run, from the Diun pins: {short image name: tag}. Used by the NetBox sync on CT 1053."""
    out = {}
    try:
        for line in open("/opt/diun/images.yml"):
            m = re.search(r'name: "([^"]+):([^":]+)"', line)
            if m:
                out[m.group(1).rsplit("/", 1)[-1]] = m.group(2)
    except OSError:
        pass
    return out



def check(url):
    if url.startswith("ping:"):
        return subprocess.run(["ping", "-c1", "-W2", url[5:]], capture_output=True).returncode == 0
    code, _ = http(url, timeout=5)
    return 0 < code < 500


def main():
    with cf.ThreadPoolExecutor(16) as ex:
        f_nodes = {n: ex.submit(node, n) for n in NODES}
        f_pbs = [ex.submit(pbs, x["name"], x["ip"], x["env"]) for x in CFG.get("pbs", [])]
        f_dns = [ex.submit(pihole, x["name"], x["ip"]) for x in CFG.get("pihole", [])]
        f_chk = [ex.submit(check, s[4]) for s in SERVICES]
        KUMA = CFG.get("kuma") or {}
        f_kuma = ex.submit(http, KUMA["url"] + "/api/status-page/heartbeat/updates") if KUMA else None
        hosts = [f_nodes[n].result() for n in NODES]
        backups = [f.result() for f in f_pbs]
        dns = [f.result() for f in f_dns]
        checks = [f.result() for f in f_chk]
        kcode, kbody = f_kuma.result() if f_kuma else (0, "")

    # OS update state from Kuma push monitors (config: kuma.os_monitor_ids, one per node in order)
    try:
        hb = json.loads(kbody)["heartbeatList"]
        ids = KUMA["os_monitor_ids"]
        for i, n in enumerate(NODES):
            beats = hb.get(str(ids[i])) or []
            hosts[i]["os"] = "unknown" if not beats else ("pending" if beats[-1]["status"] == 0 else "current")
    except Exception:
        for h in hosts:
            h["os"] = "unknown"

    try:
        detail = json.load(open("/opt/diun/updates-detail.json"))
    except Exception:
        detail = {}

    guests = {(h["name"], g["vmid"]): g for h in hosts for g in h["guests"]}
    p3 = next((h for h in hosts if h["name"] == PROXY_NODE), {})
    pf = p3.get("proxy_fw")
    fw_ok = bool(pf) and pf["enabled"] and pf["rules"] > 0 and p3.get("fw_dc") is not False
    groups = {}
    for s, ok in zip(SERVICES, checks):
        group, name, note, link, _, nd, vmid, ukey, on_demand = s
        g = guests.get((nd, vmid))
        if g is not None and g["status"] != "running":
            status = "idle" if on_demand else "down"
        else:
            status = "up" if ok else ("idle" if on_demand else "down")
        item = {"name": name, "note": note, "url": link, "status": status}
        if g and g["status"] == "running":
            item["guest"] = {"cpu": g["cpu"], "mem": g["mem"], "maxmem": g["maxmem"], "uptime": g["uptime"]}
        if ukey in detail:
            item["update"] = detail[ukey]
        if ukey == "nginx-proxy-manager" and pf is not None:
            item["fw"] = {"ok": fw_ok, "text": ("Firewall on, %d rules" % pf["rules"]) if fw_ok else "Firewall is not active"}
        groups.setdefault(group, []).append(item)

    # ---- every Proxmox guest without a configured tile gets one automatically ----
    if CFG.get("autodiscover", True):
        known = {(x[5], x[6]) for x in SERVICES}
        skip = {str(x) for x in CFG.get("ignore", [])}
        extra = [(h["name"], g) for h in hosts for g in h["guests"]
                 if (h["name"], g["vmid"]) not in known and g["name"] not in skip and str(g["vmid"]) not in skip]
        with cf.ThreadPoolExecutor(16) as ex:
            oks = list(ex.map(lambda ng: check("ping:" + ng[1]["ip"]) if ng[1].get("ip") else None, extra))
        for (nd, g), ok in zip(extra, oks):
            status = "idle" if g["status"] != "running" else ("up" if ok in (True, None) else "down")
            item = {"name": g["name"], "note": f"{g['type']} {g['vmid']} on {nd}", "url": f"http://{g['ip']}/" if g.get("ip") else "", "status": status}
            if g["status"] == "running":
                item["guest"] = {"cpu": g["cpu"], "mem": g["mem"], "maxmem": g["maxmem"], "uptime": g["uptime"]}
            groups.setdefault(CFG.get("autodiscover_group", "Other guests"), []).append(item)

    # ---- attention list ----
    att = []
    for grp in groups.values():
        for it in grp:
            if it["status"] == "down":
                att.append({"level": "bad", "title": f"{it['name']} is down", "detail": it["note"]})
    for h in hosts:
        if not h["ok"]:
            att.append({"level": "bad", "title": f"{h['name']} is unreachable", "detail": "The Proxmox API did not answer."})
        else:
            if h["mem_used"] / h["mem_total"] >= 0.9:
                att.append({"level": "warn", "title": f"{h['name']} memory is above 90%", "detail": ""})
            if h["root_used"] / h["root_total"] >= 0.85:
                att.append({"level": "warn", "title": f"{h['name']} system disk is above 85%", "detail": ""})
    for st in [s for h in hosts for s in h["storage"]]:
        if st["used"] / st["total"] >= 0.85:
            att.append({"level": "warn", "title": f"Storage {st['name']} is above 85% full", "detail": ""})
    for b in backups:
        if b["ok"] and b.get("last_ok", 0) < NOW - 30 * 3600:
            att.append({"level": "bad", "title": f"{b['name']} has no good backup in over 30 hours", "detail": ""})
        for p in b.get("problems", []):
            if p["kind"] == "error":
                att.append({"level": "bad", "title": f"{b['name']}: {p['count']} failed {p['job']} task(s) in 24h", "detail": ""})
    for d in dns:
        if not d["ok"]:
            att.append({"level": "bad", "title": f"{d['name']} is not answering its API", "detail": ""})
        elif d["gravity_age"] > 3 * 86400:
            att.append({"level": "warn", "title": f"{d['name']} blocklists are over 3 days old", "detail": ""})
    if detail:
        att.append({"level": "warn", "title": f"{len(detail)} Docker app{'s' if len(detail) > 1 else ''} with updates",
                    "detail": ", ".join(f"{k} {v['from']} to {v['to']}" for k, v in detail.items())})
    pend = [h["name"] for h in hosts if h.get("os") == "pending"]
    if pend:
        att.append({"level": "warn", "title": "OS updates pending on " + ", ".join(pend), "detail": "Run apt dist-upgrade, one host at a time."})
    rb = [h["name"] for h in hosts if h.get("reboot")]
    if rb:
        att.append({"level": "info", "title": f"{', '.join(rb)} waiting on a reboot", "detail": "A newer kernel is installed than the one running."})

    fw_off = [h["name"] for h in hosts if h["ok"] and h.get("fw_dc") is False]
    if fw_off:
        att.append({"level": "warn", "title": "Proxmox firewall is switched off on " + ", ".join(fw_off), "detail": "The datacenter firewall option is disabled."})
    if p3.get("ok") and not fw_ok:
        att.insert(0, {"level": "bad", "title": "The internet-facing proxy has no active firewall" if pf is not None else "Could not read the proxy firewall status",
                       "detail": f"Check the firewall on container {PROXY_VMID} and the datacenter firewall switch." if pf is not None else "The Proxmox API did not return it."})
    data = {"generated": NOW, "attention": att, "hosts": hosts, "backups": backups, "dns": dns,
            "groups": [{"name": k, "items": v} for k, v in groups.items()],
            "docker_updates": detail, "versions": pinned_versions(), "firewall": {"datacenter": {h["name"]: h.get("fw_dc") for h in hosts}, "proxy": pf}}
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, OUT)


if __name__ == "__main__":
    main()
