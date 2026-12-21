#!/bin/bash
# One-time server setup (safe to run again). Run from the cloned repo:
#   git clone https://github.com/askanhan/visionteam.git /opt/visionteam
#   sudo bash /opt/visionteam/scripts/server-init.sh
# What it does: packages, folders, Python venv, database + user, /etc/visionteam/visionteam.env,
# web push keys, database tables, systemd service, nightly cron, then a first deploy.
# Options: --db-name NAME (default visionteam)   --mysql "mysql -uroot -pXXX" (if root needs a password)
source "$(dirname "$0")/lib.sh"
need_root
DB_NAME=visionteam
MYSQL=(mysql)
while [ $# -gt 0 ]; do
  case $1 in
    --db-name) DB_NAME=$2; shift 2;;
    --mysql) read -r -a MYSQL <<< "$2"; shift 2;;
    *) die "unknown option $1";;
  esac
done
[ "$REPO" = /opt/visionteam ] || echo "Note: repo is at $REPO, but the service and cron files expect /opt/visionteam."

say "Packages"
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip rsync certbot curl git openssl >/dev/null
a2enmod -q ssl headers proxy proxy_http rewrite >/dev/null
ok "python3-venv rsync certbot; apache modules ssl headers proxy proxy_http rewrite"

say "Folders"
mkdir -p "$ETC" "$DATA/uploads" "$DATA/brands" /var/backups/visionteam
chown -R www-data:www-data "$DATA"; chmod 750 "$DATA"
chown root:www-data "$ETC"; chmod 750 "$ETC"
touch "$SITES"; chmod 644 "$SITES"
ok "$ETC  $DATA  /var/backups/visionteam"

say "Python environment"
[ -d "$VENV" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r "$REPO/api/requirements.txt"
ok "$VENV"

if [ ! -f "$ENVF" ]; then
  say "Database $DB_NAME"
  "${MYSQL[@]}" -e "SELECT 1" >/dev/null 2>&1 || die "cannot reach MySQL as root. Use --mysql \"mysql -uroot -pPASSWORD\""
  DBPW=$(openssl rand -hex 24)
  "${MYSQL[@]}" <<SQL
CREATE DATABASE IF NOT EXISTS \`$DB_NAME\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'visionteam'@'localhost' IDENTIFIED BY '$DBPW';
CREATE USER IF NOT EXISTS 'visionteam'@'127.0.0.1' IDENTIFIED BY '$DBPW';
ALTER USER 'visionteam'@'localhost' IDENTIFIED BY '$DBPW';
ALTER USER 'visionteam'@'127.0.0.1' IDENTIFIED BY '$DBPW';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES ON \`$DB_NAME\`.* TO 'visionteam'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES ON \`$DB_NAME\`.* TO 'visionteam'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL
  ok "database $DB_NAME, user visionteam (random password, stored only in $ENVF)"

  say "Configuration $ENVF"
  sed -e "s|^DATABASE_URL=.*|DATABASE_URL=mysql+pymysql://visionteam:$DBPW@127.0.0.1/$DB_NAME?charset=utf8mb4|" \
      "$REPO/server/visionteam.env.example" > "$ENVF"
  chown root:www-data "$ENVF"; chmod 640 "$ENVF"
  ok "written"
else
  ok "$ENVF exists, settings kept"
fi

if [ -z "$(envval VAPID_PUBLIC_KEY)" ]; then
  say "Web push keys"
  OUT=$(cd "$REPO/api" && VISIONTEAM_ENV="$ENVF" PYTHONDONTWRITEBYTECODE=1 "$VENV/bin/python" -m app.cli vapid --out "$ETC/vapid_private.pem")
  chown root:www-data "$ETC/vapid_private.pem"; chmod 640 "$ETC/vapid_private.pem"
  PUB=$(echo "$OUT" | sed -n 's/^VAPID_PUBLIC_KEY=//p')
  sed -i -e "s|^VAPID_PUBLIC_KEY=.*|VAPID_PUBLIC_KEY=$PUB|" -e "s|^VAPID_PRIVATE_KEY_FILE=.*|VAPID_PRIVATE_KEY_FILE=$ETC/vapid_private.pem|" "$ENVF"
  ok "generated"
fi

say "Database tables"
cli migrate

say "Service visionteam-api"
if systemctl list-unit-files 2>/dev/null | grep -q '^praktiko-api'; then
  systemctl disable --now praktiko-api >/dev/null 2>&1 || true; ok "old praktiko-api service stopped and disabled"
fi
cp "$REPO/server/visionteam-api.service" /etc/systemd/system/visionteam-api.service
systemctl daemon-reload
systemctl enable -q visionteam-api
systemctl restart visionteam-api
health

say "Nightly jobs"
cp "$REPO/server/cron.visionteam" /etc/cron.d/visionteam; chmod 644 /etc/cron.d/visionteam
chmod +x "$REPO"/scripts/*.sh
ok "/etc/cron.d/visionteam (cleanup 03:15, backup 03:40)"

say "First deploy"
bash "$REPO/scripts/deploy.sh" --no-pull

cat <<TXT

Server ready. Next steps (README.md has the details):
  1. Put your e-mail for certificate notices in $ENVF:   CERTBOT_EMAIL=...
     (optional now, needed for mails: SMTP_HOST, SMTP_USER, SMTP_PASSWORD, SMTP_FROM)
  2. Home page:  sudo bash $REPO/scripts/landing.sh visionteam.be
  3. Demo:       sudo bash $REPO/scripts/new-tenant.sh --demo --slug demo --name "Demo Groepspraktijk" \\
                      --short "Demo Praktijk" --domain demo.visionteam.be --brand-dir $REPO/brands/visionteam
  4. Anka:       sudo bash $REPO/scripts/new-tenant.sh --slug anka --name "Groepspraktijk Anka" \\
                      --short "Praktijk Anka" --domain anka.visionteam.be --brand-dir $REPO/brands/anka \\
                      --admin-user USERNAME --admin-name "FULL NAME" --admin-email EMAIL
TXT
