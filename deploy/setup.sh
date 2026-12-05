#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [ ! -f .env ]; then
  python3 - <<'PY'
import secrets
from pathlib import Path
values = {k: secrets.token_hex(24) for k in ['CH_PASSWORD','PG_PASSWORD','JWT_SECRET','SUPERSET_SECRET','ADMIN_PASSWORD']}
values['BIND_IP'] = '127.0.0.1'
values['DEFI_NATIVE_OVERVIEW'] = '1'
Path('.env').write_text(''.join(f'{k}={v}\n' for k,v in values.items()))
PY
fi
docker compose build --parallel=false
docker compose up -d --wait clickhouse postgres
docker compose exec -T clickhouse bash -c 'clickhouse-client --password "$CLICKHOUSE_PASSWORD" --multiquery' < ../clickhouse/init/01_schema.sql
python3 service_accounts.py
docker compose up -d --wait api
set -a
source .env
set +a
POSTGRES_PASSWORD="$PG_PASSWORD" docker compose exec -T -e POSTGRES_USER=defi -e POSTGRES_PASSWORD api python -c 'import sys; from api.deps import get_pg_conn,pwd_context; p=get_pg_conn(); c=p.cursor(); c.execute("INSERT INTO api_users (username,hashed_password,role) VALUES (%s,%s,%s) ON CONFLICT(username) DO NOTHING", ("admin",pwd_context.hash(sys.stdin.read()),"admin")); p.commit(); p.close()' <<< "$ADMIN_PASSWORD"
docker compose run --rm --no-deps superset superset db upgrade
docker compose run --rm --no-deps superset bash -c 'superset fab create-admin --username admin --firstname DeFi --lastname Admin --email admin@localhost --password "$SUPERSET_ADMIN_PASSWORD"'
docker compose run --rm --no-deps superset superset init
docker compose up -d --wait superset worker
docker compose exec -T worker dbt build --project-dir /app/dbt_project --profiles-dir /app/dbt_project
python3 verify.py --provision
python3 provision_market_dashboard.py --publish
docker compose ps
