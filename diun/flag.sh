#!/bin/bash
# Every 10 min: mirror the Kuma "updates" status page into /opt/diun/outdated (exists = something is outdated).
# nginx /updates-ok returns 503 while that file exists; the Homepage Updates tile dot follows it.
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
n=$(curl -fsS -m 10 http://192.168.7.52/api/status-page/heartbeat/updates | python3 -c "
import sys,json
d=json.load(sys.stdin)['heartbeatList']
print(sum(1 for v in d.values() if v and v[-1]['status']==0))") || exit 0   # Kuma unreachable: leave the flag as is
if [ "$n" -gt 0 ]; then touch /opt/diun/outdated; else rm -f /opt/diun/outdated; fi
