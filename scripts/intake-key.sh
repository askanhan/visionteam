#!/bin/bash
# New API key for a website form (or the phone agent), written to /etc/visionteam/keys/<practice>-<source>.key
# so the website's PHP can read it. The old key stops working.
#   sudo bash /opt/visionteam/scripts/intake-key.sh anka site
source "$(dirname "$0")/lib.sh"
need_root
P=${1:?practice slug, e.g. anka}; S=${2:-site}
mkdir -p "$ETC/keys"; chown root:www-data "$ETC/keys"; chmod 750 "$ETC/keys"
KEY=$(cli source-key --practice "$P" --code "$S" | tail -1)
[ ${#KEY} -ge 30 ] || die "could not make a key (does source '$S' exist for '$P'?)"
F="$ETC/keys/$P-$S.key"
printf '%s' "$KEY" > "$F"; chown root:www-data "$F"; chmod 640 "$F"
ok "key written to $F (readable by www-data, so PHP on this server can use it)"
