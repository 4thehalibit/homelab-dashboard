#!/usr/bin/env python3
"""Self-check for collect.py with fake Proxmox answers (no network). Run: python3 tests/test_collect.py"""
import importlib.util, json, os, sys, tempfile

d = tempfile.mkdtemp()
open(f"{d}/env", "w").write("HOMEPAGE_VAR_PVE1=secret1\nPVE_TOKEN_ID=mytoken@pve!dash\n")
json.dump({"nodes": {"pve1": "10.0.0.1", "pve2": "10.0.0.2"}, "services": []}, open(f"{d}/cfg.json", "w"))
os.environ.update(LAB_ENV=f"{d}/env", LAB_CONFIG=f"{d}/cfg.json", LAB_OUT=f"{d}/out.json")

spec = importlib.util.spec_from_file_location("collect", os.path.join(os.path.dirname(__file__), "..", "collect.py"))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

seen_headers = []
G = 1024 ** 3


def fake_jdata(url, hdr=None, **kw):
    seen_headers.append(hdr["Authorization"])
    if url.endswith("/status"):
        return {"cpu": .05, "loadavg": ["0.1"], "cpuinfo": {"cpus": 4}, "memory": {"used": G, "total": 8 * G},
                "rootfs": {"used": G, "total": 10 * G}, "uptime": 99, "current-kernel": {"release": "6.14.0-1-pve"}, "pveversion": "pve-manager/9.0.0/abc"}
    if "cluster/resources" in url:  # a cluster: EVERY node reports ALL guests
        return [{"vmid": 101, "name": "a", "type": "lxc", "status": "running", "node": "pve1"},
                {"vmid": 201, "name": "b", "type": "lxc", "status": "running", "node": "pve2"}]
    if url.endswith("/config"):
        return {"net0": "name=eth0,ip=10.0.0.51/24"}
    if url.endswith("/storage") or url.endswith("/versions") or url.endswith("/rules"):
        return []
    return {}


c.jdata = fake_jdata
h = c.node("pve1")
assert h["ok"], h
assert [g["name"] for g in h["guests"]] == ["a"], f"cluster guests leaked in: {h['guests']}"   # was the bug
assert h["guests"][0]["ip"] == "10.0.0.51" and h["guests"][0]["type"] == "lxc"
assert seen_headers[0] == "PVEAPIToken=mytoken@pve!dash=secret1", seen_headers[0]               # token id from the env file
print("ok: cluster guests filtered per node, guest IP read, token id configurable")
