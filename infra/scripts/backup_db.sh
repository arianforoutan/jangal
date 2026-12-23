#!/usr/bin/env bash
# پشتیبان‌گیری از پایگاه داده PostgreSQL/PostGIS سامانه پایش بلوط زاگرس (NFR-06)
set -euo pipefail

BACKUP_DIR="${1:-./backups}"
mkdir -p "$BACKUP_DIR"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
DB_USER="${POSTGRES_USER:-zagros_app}"
DB_NAME="${POSTGRES_DB:-zagros_oak_db}"
OUT_FILE="${BACKUP_DIR}/zagros_oak_db_${TIMESTAMP}.dump"

echo "[INFO] Creating PostGIS backup at ${OUT_FILE}..."
docker exec zagros_postgis pg_dump -U "$DB_USER" -Fc "$DB_NAME" > "$OUT_FILE"
echo "[SUCCESS] Backup completed: ${OUT_FILE}"
