#!/bin/bash
# Bring the server to the latest version in git (run after every push):
#   sudo bash /opt/visionteam/scripts/deploy.sh            git pull + build + migrate + copy + restart
#   sudo bash /opt/visionteam/scripts/deploy.sh --no-pull  same, with the files as they are
source "$(dirname "$0")/lib.sh"
need_root
cd "$REPO"
if [ "${1:-}" != "--no-pull" ]; then
  say "git pull"
  git pull --ff-only
fi

say "Build"
python3 scripts/build.py

say "Python packages"
"$VENV/bin/pip" install -q -r api/requirements.txt
ok "up to date"

say "Database"
cli migrate

say "Web app -> practices"
n=0
if [ -f "$SITES" ]; then
  while read -r d; do
    case "$d" in ''|'#'*) continue;; esac
    sync_dir "$REPO/build/web/" "$d"; ok "$d"; n=$((n+1))
    # keep Apache files written by new-tenant.sh in step with the template (upload limits, headers)
    conf=/etc/apache2/sites-available/$d.conf
    if [ -f "$conf" ] && grep -q 'Vision Team practice' "$conf"; then render_vhost "$REPO/server/apache/app.conf.tpl" "$d" "$(docroot_of "$d")"; fi
  done < "$SITES"
fi
[ $n -gt 0 ] || ok "no practices yet (scripts/new-tenant.sh adds them)"

# routing files: the repo holds a starting point; the copy on the server is the one the team edits
mkdir -p "$ETC/intake"; chown root:www-data "$ETC/intake"; chmod 750 "$ETC/intake"
for f in "$REPO"/server/intake/*.json; do
  [ -e "$f" ] || continue
  dest="$ETC/intake/$(basename "$f")"
  if [ ! -f "$dest" ]; then cp "$f" "$dest"; chown root:www-data "$dest"; chmod 640 "$dest"; ok "new routing file $dest"; fi
done

LANDING=$(envval LANDING_DOMAIN)
if [ -n "$LANDING" ] && [ -d "$(docroot_of "$LANDING")" ]; then
  sync_dir "$REPO/build/landing/" "$LANDING"; ok "home page -> $LANDING"
fi

say "Restart API"
systemctl restart visionteam-api
health
ok "version $(cat build/VERSION)"
