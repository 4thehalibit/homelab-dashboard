#!/usr/bin/env python3
"""Self-check for nginx/gen-names.py with a custom domain. Run: python3 tests/test_gen_names.py"""
import json, os, subprocess, sys, tempfile

d = tempfile.mkdtemp()
json.dump({"nodes": {"pve1": "10.0.0.1"}, "domain": "lab.example.com", "dashboard_name": "dash"}, open(f"{d}/cfg.json", "w"))
json.dump({"hosts": [{"name": "pve1", "guests": [
    {"name": "dash", "ip": "10.0.0.5"}, {"name": "My_App", "ip": "10.0.0.6"}, {"name": "dhcp-guest", "ip": None}]}]}, open(f"{d}/data.json", "w"))
json.dump({"my-app": "http://10.0.0.6:8080"}, open(f"{d}/names.json", "w"))
env = dict(os.environ, LAB_CONFIG=f"{d}/cfg.json", LAB_OUT=f"{d}/data.json", NAMES_OUT=f"{d}/names.conf", NAMES_JSON=f"{d}/names.json", NAMES_NO_RELOAD="1")
script = os.path.join(os.path.dirname(__file__), "..", "nginx", "gen-names.py")

subprocess.run([sys.executable, script], env=env, check=True)
out = open(f"{d}/names.conf").read()
assert "pve1.lab.example.com https://10.0.0.1:8006;" in out, out          # node, configured domain
assert "my-app.lab.example.com http://10.0.0.6:8080;" in out, out        # name slugged, override wins over discovered
assert "dash.lab.example.com" not in out, out                            # the dashboard host is served by nginx itself
assert "dhcp-guest" not in out, out                                      # no IP, no entry
assert ".home" not in out, out                                           # nothing hardcoded
dns = subprocess.run([sys.executable, script, "--dns"], env=env, capture_output=True, text=True, check=True).stdout.split()
assert sorted(dns) == ["dash.lab.example.com", "my-app.lab.example.com", "pve1.lab.example.com"], dns
print("ok: custom domain used, dashboard name skipped, overrides win, --dns lists the names")
