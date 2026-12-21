#!/bin/bash
# Add a practice, or update one (running it again is safe).
#
#   sudo bash /opt/visionteam/scripts/new-tenant.sh \
#       --slug delinde --name "Groepspraktijk De Linde" --short "De Linde" --domain delinde.visionteam.be \
#       --color "#7a3e8e" --admin-user eva --admin-name "Eva Peeters" --admin-email EMAIL
#
# Branding: --brand-dir DIR (theme.json, logo.png, mark.png, icons; see brands/anka) or only --color "#rrggbb"
#           (then a palette, a logo with the initials and all app icons are generated). --accent, --letters, --subtitle
# Agenda:   --rooms "Kamer 1,Kamer 2,Kamer 3"   --evening "16-20,17-21"   (defaults shown)
# Other:    --domain twice for an own domain too (delinde.visionteam.be and agenda.delinde.be)
#           --demo        sales demo: runs in the browser with voorbeelddata, no accounts, nothing stored
#           --no-vhost    database and files only; you write the Apache config yourself
source "$(dirname "$0")/lib.sh"
need_root
[ -f "$ENVF" ] || die "run scripts/server-init.sh first"

ARGS=(); DOMAINS=(); VHOST=1
while [ $# -gt 0 ]; do
  case $1 in
    --no-vhost) VHOST=0; shift;;
    --domain) DOMAINS+=("${2,,}"); ARGS+=(--domain "${2,,}"); shift 2;;
    --brand-dir) [ -d "$2" ] || die "brand folder not found: $2"; ARGS+=(--brand-dir "$(realpath "$2")"); shift 2;;
    *) ARGS+=("$1"); shift;;
  esac
done
[ ${#DOMAINS[@]} -gt 0 ] || die "give at least one --domain"

say "Practice in the database"
cli new-tenant "${ARGS[@]}"

ensure_build
for d in "${DOMAINS[@]}"; do
  say "$d"
  add_site "$d"
  sync_dir "$REPO/build/web/" "$d"; ok "app copied to $(docroot_of "$d")"
  if [ $VHOST = 1 ]; then
    vhost_with_cert "$REPO/server/apache/app.conf.tpl" "$d" "$(docroot_of "$d")"
  fi
  health "$d"
done

say "Done"
for d in "${DOMAINS[@]}"; do echo "    https://$d"; done
echo "    More users: the admin adds them in the app (Instellingen > Beheer)."
echo "    Key for a website form: sudo bash $REPO/scripts/cli.sh source-key --practice SLUG --code site"
