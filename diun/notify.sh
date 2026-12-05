#!/bin/sh
# Diun script notifier: record every tag it reports; check.sh decides which are newer than the pin.
echo "$DIUN_ENTRY_IMAGE" >> /data/found.txt
