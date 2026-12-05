#!/usr/bin/env python3
"""Reads your Proxmox nodes (read-only) and writes /opt/homepage/topology/data.json for topology.html.
Runs every minute from topology-gen.timer. Needs a PVEAuditor API token per node in
/opt/homepage/homepage.env as HOMEPAGE_VAR_<NODE>=<secret> (NODE upper-case, e.g. HOMEPAGE_VAR_PVE1).
Describe your nodes, guests and traffic flows in /opt/homepage/topology-meta.json (see the example)."""
import json, os, re, ssl, sys, time, urllib.request

BASE = "/opt/homepage"
TOKEN_ID = os.environ.get("PVE_TOKEN_ID", "homepage@pve!homepage")  # user@realm!tokenname
CTX = ssl.create_default_context()
CTX.check_hostname = False  # Proxmox certs are self-signed; this is your LAN
CTX.verify_mode = ssl.CERT_NONE


def read_env():
    env = {}
    for line in open(f"{BASE}/homepage.env"):
        if "=" in line and not line.startswith("#"):
            k, v = line.rstrip("\n").split("=", 1)
            env[k] = v.strip("\"'")
    return env


def api(ip, secret, path):
    req = urllib.request.Request(f"https://{ip}:8006/api2/json{path}",
                                 headers={"Authorization": f"PVEAPIToken={TOKEN_ID}={secret}"})
    with urllib.request.urlopen(req, timeout=5, context=CTX) as f:
        return json.load(f)["data"]


def fetch_node(name, ip, secret):
    st = api(ip, secret, f"/nodes/{name}/status")
    guests = []
    for kind, path in (("lxc", "lxc"), ("vm", "qemu")):
        for g in api(ip, secret, f"/nodes/{name}/{path}"):
            cfg = api(ip, secret, f"/nodes/{name}/{path}/{g['vmid']}/config")
            net = cfg.get("net0", "") if kind == "lxc" else cfg.get("ipconfig0", "")
            m = re.search(r"ip=(\d+\.\d+\.\d+\.\d+)", net)
            guests.append({"id": g["vmid"], "name": g.get("name", str(g["vmid"])), "type": kind,
                           "status": g["status"], "ip": m.group(1) if m else None,
                           "cpu": round(g.get("cpu", 0), 3), "mem": g.get("mem", 0),
                           "maxmem": g.get("maxmem", 0), "uptime": g.get("uptime", 0)})
    return {"cpu_model": st["cpuinfo"]["model"], "cores": st["cpuinfo"]["cpus"], "cpu": round(st["cpu"], 3),
            "mem": st["memory"]["used"], "maxmem": st["memory"]["total"], "uptime": st["uptime"],
            "pve": st["pveversion"].split("/")[1], "guests": guests}


def main():
    meta = json.load(open(f"{BASE}/topology-meta.json"))
    env = read_env()
    global TOKEN_ID
    TOKEN_ID = env.get("PVE_TOKEN_ID", TOKEN_ID)
    data_path = f"{BASE}/topology/data.json"
    try:
        old = {n["name"]: n for n in json.load(open(data_path))["nodes"]}
    except Exception:
        old = {}
    nodes = []
    for name, nm in meta["nodes"].items():
        base = {"name": name, "ip": nm["ip"], "machine": nm.get("machine", ""), "storage": nm.get("storage", ""), "port": nm.get("port")}
        try:
            nodes.append({**base, "up": True, **fetch_node(name, nm["ip"], env["HOMEPAGE_VAR_" + name.upper()])})
        except Exception as e:  # keep the last known guests so one dead node does not blank the map
            print(f"{name}: {e}", file=sys.stderr)
            prev = old.get(name, {"guests": []})
            nodes.append({**prev, **base, "up": False, "guests": [{**g, "status": "unknown"} for g in prev.get("guests", [])]})
    undocumented = []
    for n in nodes:
        for g in n["guests"]:
            m = meta["guests"].get(g["name"])
            g.update(kind=(m or {}).get("kind", "app"), role=(m or {}).get("role", ""), url=(m or {}).get("url", ""), known=bool(m))
            if not m:
                undocumented.append(g["name"])
    os.makedirs(os.path.dirname(data_path), exist_ok=True)
    tmp = data_path + ".tmp"
    json.dump({"updated": int(time.time()), "nodes": nodes, "kinds": meta["kinds"], "flows": meta["flows"], "undocumented": undocumented}, open(tmp, "w"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, data_path)


if __name__ == "__main__":
    main()
