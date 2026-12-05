#!/bin/sh
# (Re)create the Diun container. Safe to rerun; state lives in /opt/diun.
docker rm -f diun >/dev/null 2>&1
docker run -d --name diun --restart unless-stopped -v /opt/diun:/data -e TZ=America/Chicago \
  -e DIUN_DB_PATH=/data/diun.db -e DIUN_WATCH_SCHEDULE="0 9 * * *" -e DIUN_WATCH_RUNONSTARTUP=true \
  -e DIUN_WATCH_FIRSTCHECKNOTIF=true -e DIUN_PROVIDERS_FILE_FILENAME=/data/images.yml \
  -e DIUN_NOTIF_SCRIPT_CMD=/data/notify.sh crazymax/diun:4.34.0
