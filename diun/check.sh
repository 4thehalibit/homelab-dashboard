#!/bin/bash
# Daily: compare Diun's found tags with the pins in images.yml, push the result to Kuma and
# write updates.json ({"app": "newest version"}) which the Homepage tiles turn into badges.
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
cd /opt/diun && . ./diun.env
out=""; n=0; json=""; json2=""
while read -r img; do
  repo=${img%:*}; pin=${img##*:}; n=$((n+1))
  repo_s=${repo#docker.io/library/}; repo_s=${repo_s#docker.io/}
  tags=$(grep -E "^(docker.io/(library/)?)?$repo_s:" found.txt 2>/dev/null | sed 's/.*://' | sort -uV)
  [ -z "$tags" ] && { out="$out; $repo_s: no Diun data yet"; continue; }
  top=$(printf '%s\n' "$tags" | tail -1)
  if [ "$top" != "$pin" ] && [ "$(printf '%s\n%s\n' "$pin" "$top" | sort -V | tail -1)" = "$top" ]; then
    out="$out; ${repo_s##*/} $pin -> $top"; json="$json\"${repo_s##*/}\":\"$top\","; json2="$json2\"${repo_s##*/}\":{\"from\":\"$pin\",\"to\":\"$top\"},"; fi
done < <(grep -oP '(?<=name: ")[^"]+' images.yml)
echo "{${json%,}}" > updates.json
echo "{${json2%,}}" > updates-detail.json
if [ -z "$out" ]; then s=up; m="All $n watched images current"; else s=down; m="Updates available:${out#;}"; fi
echo "$(date '+%F %T') $s $m"
[ -n "${DRY:-}" ] || curl -fsS -m 10 -o /dev/null -G "$DOCKER_PUSH" --data-urlencode "status=$s" --data-urlencode "msg=$m"
