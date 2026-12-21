#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/v1forum}"
ENV_FILE="${PROJECT_DIR}/.env"
BACKUP_DIR="${BACKUP_DIR:-${PROJECT_DIR}/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y-%m-%d_%H-%M-%S)"

if [[ -n "${POSTGRES_DB:-}" ]]; then
  TARGET="${BACKUP_DIR}/v1forum_${STAMP}.sql.gz"
  PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump \
    -h "${POSTGRES_HOST:-127.0.0.1}" \
    -p "${POSTGRES_PORT:-5432}" \
    -U "${POSTGRES_USER:-v1forum}" \
    --no-owner \
    --clean \
    --if-exists \
    "${POSTGRES_DB}" | gzip -c > "$TARGET"
  find "$BACKUP_DIR" -name "v1forum_*.sql.gz" -mtime +"$KEEP_DAYS" -delete
  echo "PostgreSQL backup created: ${TARGET}"
else
  DB_PATH="${DB_PATH:-${PROJECT_DIR}/db.sqlite3}"
  TARGET="${BACKUP_DIR}/v1forum_${STAMP}.sqlite3"
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "$DB_PATH" ".backup '$TARGET'"
  else
    cp "$DB_PATH" "$TARGET"
  fi
  gzip -f "$TARGET"
  find "$BACKUP_DIR" -name "v1forum_*.sqlite3.gz" -mtime +"$KEEP_DAYS" -delete
  echo "SQLite backup created: ${TARGET}.gz"
fi
