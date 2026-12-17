#!/usr/bin/env bash
set -euo pipefail

DB_PATH="${DB_PATH:-/opt/v1forum/db.sqlite3}"
BACKUP_DIR="${BACKUP_DIR:-/opt/v1forum/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y-%m-%d_%H-%M-%S)"
TARGET="$BACKUP_DIR/v1forum_${STAMP}.sqlite3"

if command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "$DB_PATH" ".backup '$TARGET'"
else
  cp "$DB_PATH" "$TARGET"
fi

gzip -f "$TARGET"
find "$BACKUP_DIR" -name "v1forum_*.sqlite3.gz" -mtime +"$KEEP_DAYS" -delete
echo "Backup created: ${TARGET}.gz"
