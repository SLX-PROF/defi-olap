#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [ ! -f .env ]; then
  python3 - <<'PY'
import secrets
from pathlib import Path
values = {k: secrets.token_hex(24) for k in ['CH_PASSWORD','PG_PASSWORD','JWT_SECRET','SUPERSET_SECRET','ADMIN_PASSWORD']}
values['BIND_IP'] = '100.126.2.25'
Path('.env').write_text(''.join(f'{k}={v}\n' for k,v in values.items()))
PY
fi
docker compose build --parallel=false
docker compose up -d clickhouse postgres
docker compose up -d api
docker compose exec -T api python - <<'PY'
import os
import psycopg2
from api.deps import pwd_context
from pathlib import Path
# Password arrives over stdin from the caller below instead of the image.
PY
set -a
source .env
set +a
printf '%s' "$ADMIN_PASSWORD" | docker compose exec -T api python -c 'import sys; from api.deps import get_pg_conn,pwd_context; p=get_pg_conn(); c=p.cursor(); c.execute("INSERT INTO api_users (username,hashed_password,role) VALUES (%s,%s,%s) ON CONFLICT(username) DO UPDATE SET hashed_password=EXCLUDED.hashed_password", ("admin",pwd_context.hash(sys.stdin.read()),"admin")); p.commit(); p.close()'
docker compose run --rm --no-deps superset superset db upgrade
docker compose run --rm --no-deps superset bash -c 'superset fab create-admin --username admin --firstname DeFi --lastname Admin --email admin@localhost --password "$SUPERSET_ADMIN_PASSWORD"'
docker compose run --rm --no-deps superset superset init
docker compose up -d superset worker
docker compose ps
