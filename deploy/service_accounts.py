"""Подготовка ограниченных учётных записей API и Superset."""
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
path = Path('.env')
lines = path.read_text().splitlines()
env = dict(line.split('=', 1) for line in lines if line and not line.startswith('#') and '=' in line)
accounts = {
    'API_CH_USER': 'defi_api', 'API_CH_PASSWORD': secrets.token_hex(24),
    'BI_CH_USER': 'defi_bi', 'BI_CH_PASSWORD': secrets.token_hex(24),
    'API_PG_USER': 'defi_api', 'API_PG_PASSWORD': secrets.token_hex(24),
}
new_lines = []
for key, value in accounts.items():
    if key not in env:
        new_lines.append(f'{key}={value}')
        env[key] = value
    if key.endswith('_USER') and env[key] != value:
        raise ValueError(f'Некорректная служебная учётная запись: {key}')
    if key.endswith('_PASSWORD') and not re.fullmatch('[a-f0-9]{48}', env[key]):
        raise ValueError(f'Некорректный формат служебного пароля: {key}')


def run(container, command, sql):
    result = subprocess.run(['docker', 'compose', 'exec', '-T', container, *command], input=sql, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f'Не удалось создать или настроить роль в {container}. Код {result.returncode}')


run('clickhouse', ['bash', '-c', 'clickhouse-client --password "$CLICKHOUSE_PASSWORD" --multiquery'], f"""
CREATE USER IF NOT EXISTS defi_api IDENTIFIED WITH sha256_password BY '{env['API_CH_PASSWORD']}';
ALTER USER defi_api IDENTIFIED WITH sha256_password BY '{env['API_CH_PASSWORD']}';
GRANT SELECT ON default.fct_defi_metrics TO defi_api;
GRANT SELECT ON default.dim_protocol TO defi_api;
GRANT SELECT ON default.dim_chain TO defi_api;
GRANT SELECT ON default.ingestion_runs TO defi_api;
CREATE USER IF NOT EXISTS defi_bi IDENTIFIED WITH sha256_password BY '{env['BI_CH_PASSWORD']}';
ALTER USER defi_bi IDENTIFIED WITH sha256_password BY '{env['BI_CH_PASSWORD']}';
ALTER USER defi_bi SETTINGS max_threads = 1, max_block_size = 8192, max_read_buffer_size = 65536;
GRANT SELECT ON analytics.* TO defi_bi;
GRANT SELECT ON default.fct_defi_metrics TO defi_bi;
GRANT SELECT ON default.dim_protocol TO defi_bi;
GRANT SELECT ON default.dim_chain TO defi_bi;
""")
run('postgres', ['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'defi', '-d', 'defi_meta'], f"""
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'defi_api') THEN CREATE ROLE defi_api LOGIN; END IF;
END $$;
ALTER ROLE defi_api PASSWORD '{env['API_PG_PASSWORD']}';
GRANT CONNECT ON DATABASE defi_meta TO defi_api;
GRANT USAGE ON SCHEMA public TO defi_api;
GRANT SELECT ON api_users TO defi_api;
GRANT INSERT ON query_log TO defi_api;
GRANT USAGE ON SEQUENCE query_log_id_seq TO defi_api;
""")

if new_lines:
    with tempfile.NamedTemporaryFile(mode='w', dir='.', delete=False) as output:
        output.write('\n'.join(lines + new_lines) + '\n')
    os.replace(output.name, path)
print('Созданы роли чтения для API и Superset и роль записи журнала запросов')
