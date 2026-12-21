# Shared helpers for the Vision Team server scripts. Sourced, not run.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ETC=/etc/visionteam
ENVF=$ETC/visionteam.env
SITES=$ETC/sites                 # one practice domain per line; deploy.sh copies the app to each
DATA=/var/lib/visionteam
VENV=$REPO/venv
PORT=8010

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '    \033[32m%s\033[0m\n' "$*"; }
die()  { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
need_root() { [ "$(id -u)" = 0 ] || die "run as root (sudo)"; }

envval() { if [ -f "$ENVF" ]; then grep -E "^$1=" "$ENVF" | tail -1 | cut -d= -f2- || true; fi; }

# app.cli as www-data, so files it writes (brand images) belong to the API user
cli() { (cd "$REPO/api" && sudo -u www-data env VISIONTEAM_ENV="$ENVF" PYTHONDONTWRITEBYTECODE=1 "$VENV/bin/python" -m app.cli "$@"); }

docroot_of() { echo "/var/www/$1/public_html"; }

ensure_build() { [ -f "$REPO/build/VERSION" ] || python3 "$REPO/scripts/build.py"; }

sync_dir() {  # sync_dir <src/> <domain>
  local root; root=$(docroot_of "$2")
  mkdir -p "$root"
  rsync -a --delete --exclude '.well-known' "$1" "$root/"
  chown -R root:www-data "$root"; chmod -R u=rwX,g=rX,o=rX "$root"
}

add_site() { mkdir -p "$ETC"; touch "$SITES"; grep -qxF "$1" "$SITES" || echo "$1" >> "$SITES"; }

has_cert() { [ -f "/etc/letsencrypt/live/$1/fullchain.pem" ]; }

# render_vhost <template> <domain> <docroot> [alias-line]
# Without a certificate only the port-80 part is written (enough for Let's Encrypt).
render_vhost() {
  local tpl=$1 domain=$2 docroot=$3 alias=${4:-} conf re
  conf=/etc/apache2/sites-available/$2.conf
  re=$(printf '%s' "$domain" | sed 's/\./\\\\./g')
  if [ -f "$conf" ] && ! grep -q 'Vision Team' "$conf" && [ ! -f "$conf.before-visionteam" ]; then
    cp "$conf" "$conf.before-visionteam"; ok "kept your old file as $conf.before-visionteam"
  fi
  { if has_cert "$domain"; then cat "$tpl"; else sed '/^#__HTTPS__/,$d' "$tpl"; fi; } \
    | sed -e "s|__DOMAIN_RE__|$re|g" -e "s|__DOMAIN__|$domain|g" -e "s|__DOCROOT__|$docroot|g" -e "s|__ALIAS__|$alias|g" \
    | { if [ -f /etc/letsencrypt/options-ssl-apache.conf ]; then cat; else grep -v 'options-ssl-apache.conf'; fi; } \
    > "$conf"
  a2ensite -q "$domain.conf" >/dev/null
  if ! apachectl configtest >/dev/null 2>&1; then
    apachectl configtest || true
    die "apache config error (file: $conf)"
  fi
  systemctl reload apache2
}

# vhost_with_cert <template> <domain> <docroot> [extra-domain]
vhost_with_cert() {
  local tpl=$1 domain=$2 docroot=$3 extra=${4:-} alias='' email
  local -a args
  [ -n "$extra" ] && alias="ServerAlias $extra"
  render_vhost "$tpl" "$domain" "$docroot" "$alias"
  if ! has_cert "$domain"; then
    email=$(envval CERTBOT_EMAIL)
    [ -n "$email" ] || die "set CERTBOT_EMAIL in $ENVF (Let's Encrypt sends expiry warnings there), then run this again"
    args=(-d "$domain"); [ -n "$extra" ] && args+=(-d "$extra")
    say "Let's Encrypt certificate for $domain $extra"
    certbot certonly --webroot -w "$docroot" "${args[@]}" --cert-name "$domain" \
      --non-interactive --agree-tos -m "$email" --keep-until-expiring \
      || die "certbot failed. Does the DNS of $domain point to this server? (dig +short $domain)"
    render_vhost "$tpl" "$domain" "$docroot" "$alias"
  fi
  ok "https://$domain is live"
}

health() {  # health [domain]
  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if curl -fsS -H "Host: ${1:-localhost}" "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then ok "API answers"; return 0; fi
    sleep 1
  done
  die "API does not answer. Look at: journalctl -u visionteam-api -n 50"
}
