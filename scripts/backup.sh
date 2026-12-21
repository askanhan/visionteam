#!/bin/bash
# Nightly backup (cron): database dump + uploaded photos + brand images, 14 days kept.
source "$(dirname "$0")/lib.sh"
need_root
OUT=/var/backups/visionteam; mkdir -p "$OUT"; chmod 700 "$OUT"
DB=$(envval DATABASE_URL | sed -E 's|.*/([^/?]+)(\?.*)?$|\1|')
STAMP=$(date +%Y%m%d)
mysqldump --single-transaction "$DB" | gzip > "$OUT/db-$STAMP.sql.gz"
tar -czf "$OUT/files-$STAMP.tar.gz" -C "$DATA" uploads brands
find "$OUT" -name '*.gz' -mtime +14 -delete
echo "backup ok: $OUT/db-$STAMP.sql.gz"
