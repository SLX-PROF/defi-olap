"""Run on the VPS. Reads secrets without printing them."""
import json
from pathlib import Path
import urllib.request
import urllib.parse
import urllib.error
import http.cookiejar

env = dict(line.split('=', 1) for line in Path(__file__).with_name('.env').read_text().splitlines() if '=' in line)
host = env['BIND_IP']
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def request(port, path, data=None, token=None, form=False, csrf=None):
    headers = {}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if csrf:
        headers['X-CSRFToken'] = csrf
        headers['Referer'] = f'http://{host}:{port}/'
    if data is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        data = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
    with opener.open(urllib.request.Request(f'http://{host}:{port}{path}', data=data, headers=headers), timeout=30) as response:
        return json.load(response)


assert request(18000, '/health')['status'] == 'ok'
try:
    request(18000, '/protocols')
    raise AssertionError('Anonymous access allowed')
except urllib.error.HTTPError as error:
    assert error.code == 401
token = request(18000, '/token', {'username':'admin', 'password':env['ADMIN_PASSWORD']}, form=True)['access_token']
protocols = request(18000, '/protocols', token=token)
assert len(protocols) >= 1
slug = protocols[0]['slug']
query = '?start_date=2026-11-01&end_date=2026-12-04'
tvl = request(18000, f'/tvl/{slug}' + query, token=token)
assert tvl['points']
comparison = request(18000, '/compare' + query + '&slugs=' + slug, token=token)
assert comparison['dates']
print('API: health, authentication, protocols, TVL, compare OK;', len(protocols), 'protocols;', len(tvl['points']), 'TVL points in checked range')
bi_token = request(18088, '/api/v1/security/login', {'username':'admin','password':env['ADMIN_PASSWORD'],'provider':'db','refresh':True})['access_token']
print('Superset: administrator authentication OK')
csrf = request(18088, '/api/v1/security/csrf_token/', token=bi_token)['result']
databases = request(18088, '/api/v1/database/', token=bi_token)['result']
if not any(db['database_name'] == 'DeFi ClickHouse' for db in databases):
    request(18088, '/api/v1/database/', {
        'database_name':'DeFi ClickHouse',
        'sqlalchemy_uri':f"clickhousedb://default:{env['CH_PASSWORD']}@clickhouse:8123/default",
        'expose_in_sqllab':True,
        'allow_dml':False,
    }, token=bi_token, csrf=csrf)
    print('Superset: ClickHouse connection registered')
else:
    print('Superset: ClickHouse connection exists')
databases = request(18088, '/api/v1/database/', token=bi_token)['result']
database_id = next(db['id'] for db in databases if db['database_name'] == 'DeFi ClickHouse')
datasets = request(18088, '/api/v1/dataset/', token=bi_token)['result']
if not any(dataset['table_name'] == 'fct_defi_metrics' for dataset in datasets):
    request(18088, '/api/v1/dataset/', {'database':database_id, 'schema':'default', 'table_name':'fct_defi_metrics'}, token=bi_token, csrf=csrf)
    print('Superset: TVL dataset registered')
