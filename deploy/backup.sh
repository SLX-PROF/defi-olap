#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
backup_root="${BACKUP_ROOT:-$(cd ../.. && pwd)/backups}"
mkdir -p "$backup_root"
exec 9>"$backup_root/.lock"
flock -n 9
temporary=$(mktemp -d "$backup_root/.partial.XXXXXX")
scratch="defi_restore_$(date +%s)_$$"

ch() {
  docker compose exec -T clickhouse bash -c 'clickhouse-client --password "$CLICKHOUSE_PASSWORD" "$@"' -- "$@"
}
pg() {
  docker compose exec -T postgres "$@"
}
cleanup() {
  if [[ "${1:-}" == "--check-restore" ]]; then
    ch --query "DROP DATABASE IF EXISTS $scratch" >/dev/null 2>&1 || true
    pg dropdb -U defi --if-exists "$scratch" >/dev/null 2>&1 || true
  fi
  rm -f -- "$temporary"/* 2>/dev/null || true
  rmdir -- "$temporary" 2>/dev/null || true
}
trap 'cleanup "$@"' EXIT

bi_database=$(sed -n 's/^SUPERSET_PG_DB=//p' .env)
pg pg_dump -Fc -U defi defi_meta > "$temporary/defi_meta.dump"
pg pg_dump -Fc -U defi "${bi_database:-superset}" > "$temporary/superset.dump"
tables=(dim_protocol dim_chain dim_date dim_metric fct_defi_metrics)
if [[ "$(ch --query 'EXISTS TABLE ingestion_runs')" == 1 ]]; then
  tables+=(ingestion_runs)
fi
for table in "${tables[@]}"; do
  ch --query "SHOW CREATE TABLE $table FORMAT TSVRaw" | sed '1s/^CREATE TABLE default\./CREATE TABLE /' > "$temporary/$table.sql"
  ch --query "SELECT * FROM $table FORMAT Native" | gzip > "$temporary/$table.native.gz"
done

if [[ "${1:-}" == "--check-restore" ]]; then
  ch --query "CREATE DATABASE $scratch"
  for table in "${tables[@]}"; do
    ch --database "$scratch" --queries-file /dev/stdin < "$temporary/$table.sql"
    gzip -dc "$temporary/$table.native.gz" | ch --database "$scratch" --query "INSERT INTO $table SETTINGS throw_if_no_data_to_insert=0 FORMAT Native"
  done
  ch --query "SELECT count() AS restored_facts FROM $scratch.fct_defi_metrics"
  for db in defi_meta superset; do
    pg createdb -U defi "$scratch"
    pg pg_restore --exit-on-error -U defi -d "$scratch" < "$temporary/$db.dump"
    if [[ "$db" == defi_meta ]]; then
      pg psql -U defi -d "$scratch" -v ON_ERROR_STOP=1 -c 'SELECT count(*) AS restored_users FROM api_users'
    else
      pg psql -U defi -d "$scratch" -v ON_ERROR_STOP=1 -c 'SELECT count(*) AS restored_datasets FROM tables'
    fi
    pg dropdb -U defi "$scratch"
  done
fi

destination="$backup_root/$(date -u +%Y%m%dT%H%M%SZ)"
mv -T -- "$temporary" "$destination"
find "$backup_root" -mindepth 1 -maxdepth 1 -type d -name '20??????T??????Z' -mtime +13 -exec rm -r -- {} +
printf 'Резервная копия сохранена: %s\n' "$destination"
