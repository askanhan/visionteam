#!/bin/bash
# Home page (visionteam.be): copies build/landing and sets up Apache + certificate.
#   sudo bash /opt/visionteam/scripts/landing.sh visionteam.be
source "$(dirname "$0")/lib.sh"
need_root
[ -f "$ENVF" ] || die "run scripts/server-init.sh first"
D=${1:-$(envval LANDING_DOMAIN)}; D=${D:-visionteam.be}
ensure_build
say "Home page $D"
sync_dir "$REPO/build/landing/" "$D"
if grep -q '^LANDING_DOMAIN=' "$ENVF"; then sed -i "s|^LANDING_DOMAIN=.*|LANDING_DOMAIN=$D|" "$ENVF"; else echo "LANDING_DOMAIN=$D" >> "$ENVF"; fi
WWW=''
MYIP=$(curl -4 -fsS https://api.ipify.org 2>/dev/null || true)
if [ -n "$MYIP" ] && getent ahostsv4 "www.$D" | grep -q "$MYIP"; then WWW="www.$D"; ok "www.$D also points here"; fi
vhost_with_cert "$REPO/server/apache/landing.conf.tpl" "$D" "$(docroot_of "$D")" "$WWW"
