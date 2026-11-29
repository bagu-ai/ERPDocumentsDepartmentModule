#!/usr/bin/env bash
# 备份：数据库 dump + filestore 打包，保留 N 天。建议每日 02:00 cron。
set -euo pipefail
DB="${DB:-odoo_qa}"
DATA_DIR="${DATA_DIR:-/data/odoo}"
BACKUP_DIR="${BACKUP_DIR:-/data/backup}"
KEEP="${KEEP:-30}"
TS="$(date +%Y%m%d_%H%M%S)"
mkdir -p "${BACKUP_DIR}"

pg_dump -Fc -d "${DB}" -f "${BACKUP_DIR}/db_${DB}_${TS}.dump"
tar -czf "${BACKUP_DIR}/filestore_${DB}_${TS}.tar.gz" -C "${DATA_DIR}" "filestore/${DB}"

find "${BACKUP_DIR}" -name "db_${DB}_*.dump" -mtime +"${KEEP}" -delete
find "${BACKUP_DIR}" -name "filestore_${DB}_*.tar.gz" -mtime +"${KEEP}" -delete

echo "backup done: ${BACKUP_DIR} (db + filestore, keep ${KEEP} days)"
