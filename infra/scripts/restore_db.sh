#!/usr/bin/env bash
# بازیابی پایگاه داده PostgreSQL/PostGIS از فایل پشتیبان (NFR-06)
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_file.dump>"
  exit 1
fi

BACKUP_FILE="$1"
DB_USER="${POSTGRES_USER:-zagros_app}"
DB_NAME="${POSTGRES_DB:-zagros_oak_db}"

echo "[INFO] Restoring ${BACKUP_FILE} into ${DB_NAME}..."
cat "$BACKUP_FILE" | docker exec -i zagros_postgis pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists
echo "[SUCCESS] Database restore completed."
