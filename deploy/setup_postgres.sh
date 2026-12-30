#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
VENV_PY="${PROJECT_DIR}/venv/bin/python"
ENV_FILE="${PROJECT_DIR}/.env"
DB_NAME="${POSTGRES_DB:-v1forum}"
DB_USER="${POSTGRES_USER:-v1forum}"
DB_HOST="${POSTGRES_HOST:-127.0.0.1}"
DB_PORT="${POSTGRES_PORT:-5432}"
DB_PASS="${POSTGRES_PASSWORD:-$("$VENV_PY" -c "import secrets; print(secrets.token_urlsafe(24))")}"

if ! command -v psql >/dev/null 2>&1; then
  echo "psql not found. Install PostgreSQL first." >&2
  exit 1
fi

if ! pg_isready -h "$DB_HOST" -p "$DB_PORT" >/dev/null 2>&1; then
  echo "PostgreSQL is not accepting connections on ${DB_HOST}:${DB_PORT}." >&2
  echo "Start it with: sudo systemctl enable --now postgresql" >&2
  exit 1
fi

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
  PSQL_PREFIX=(runuser -u postgres -- psql)
else
  PSQL_PREFIX=(sudo -u postgres psql)
fi

"${PSQL_PREFIX[@]}" -v ON_ERROR_STOP=1 --set=db_user="$DB_USER" --set=db_pass="$DB_PASS" <<'SQL'
SELECT format('CREATE ROLE %I WITH LOGIN PASSWORD %L', :'db_user', :'db_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'db_user')\gexec
SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', :'db_user', :'db_pass')\gexec
SQL

"${PSQL_PREFIX[@]}" -v ON_ERROR_STOP=1 --set=db_name="$DB_NAME" --set=db_user="$DB_USER" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER %I ENCODING ''UTF8''', :'db_name', :'db_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name')\gexec
SQL

DUMP_FILE=""
if [[ -f "${PROJECT_DIR}/db.sqlite3" ]] && ! grep -q '^POSTGRES_DB=' "$ENV_FILE" 2>/dev/null; then
  DUMP_FILE="$(mktemp /tmp/v1forum_sqlite_XXXXXX.json)"
  (cd "$PROJECT_DIR" && "$VENV_PY" manage.py migrate --noinput)
  (cd "$PROJECT_DIR" && "$VENV_PY" manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.Permission -e admin.LogEntry -e sessions.Session -o "$DUMP_FILE")
fi

"$VENV_PY" - "$ENV_FILE" "$DB_NAME" "$DB_USER" "$DB_PASS" "$DB_HOST" "$DB_PORT" <<'PY'
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
updates = {
    "POSTGRES_DB": sys.argv[2],
    "POSTGRES_USER": sys.argv[3],
    "POSTGRES_PASSWORD": sys.argv[4],
    "POSTGRES_HOST": sys.argv[5],
    "POSTGRES_PORT": sys.argv[6],
}
lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
seen = set()
out = []
for line in lines:
    stripped = line.strip()
    if stripped and not stripped.startswith("#") and "=" in stripped:
        k = stripped.split("=", 1)[0].strip()
        if k in updates:
            out.append(f"{k}={updates[k]}")
            seen.add(k)
            continue
    out.append(line)
for k, v in updates.items():
    if k not in seen:
        out.append(f"{k}={v}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

chmod 600 "$ENV_FILE"
(cd "$PROJECT_DIR" && "$VENV_PY" manage.py migrate)

if [[ -n "$DUMP_FILE" && -s "$DUMP_FILE" ]]; then
  (cd "$PROJECT_DIR" && "$VENV_PY" manage.py loaddata "$DUMP_FILE")
  rm -f "$DUMP_FILE"
fi

echo "PostgreSQL (${DB_NAME} @ ${DB_HOST}:${DB_PORT}) configured and migrated."
