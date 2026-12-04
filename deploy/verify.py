"""Проверка рабочих сервисов. Значения секретов не выводятся."""
import argparse
import http.cookiejar
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path


env = dict(line.split('=', 1) for line in Path(__file__).with_name('.env').read_text().splitlines() if '=' in line)
host = env['BIND_IP']
bi_host = os.getenv('DEFI_BI_HOST', host)
bi_port = int(os.getenv('DEFI_BI_PORT', '18088'))
opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)


def request(port, path, data=None, token=None, form=False, csrf=None, method=None, read_json=True):
    headers = {}
    endpoint = bi_host if port == bi_port else host
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if csrf:
        headers['X-CSRFToken'] = csrf
        headers['Referer'] = f'http://{endpoint}:{port}/'
    if data is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        data = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
    req = urllib.request.Request(f'http://{endpoint}:{port}{path}', data=data, headers=headers, method=method)
    with opener.open(req, timeout=30) as response:
        return json.load(response) if read_json else response.read().decode()


def configure_bi(token, check_data=True):
    csrf = request(bi_port, '/api/v1/security/csrf_token/', token=token)['result']
    databases = request(bi_port, '/api/v1/database/', token=token)['result']
    existing = next((db for db in databases if db['database_name'] in {'DeFi ClickHouse', 'Хранилище DeFi'}), None)
    if existing is None or existing['database_name'] != 'Хранилище DeFi':
        result = request(
            bi_port, f"/api/v1/database/{existing['id']}" if existing else '/api/v1/database/',
            {
                'database_name': 'Хранилище DeFi',
                'sqlalchemy_uri': f"clickhousedb://{env['BI_CH_USER']}:{env['BI_CH_PASSWORD']}@clickhouse:8123/default",
                'expose_in_sqllab': True, 'allow_dml': False,
            },
            token=token, csrf=csrf, method='PUT' if existing else 'POST',
        )
        database_id = result['id']
    else:
        database_id = existing['id']
    datasets = request(bi_port, '/api/v1/dataset/', token=token)['result']
    for table, description in {
        'bi_metrics_daily': 'Общий TVL, объём торгов и комиссии в долларах США',
        'bi_tvl_by_chain': 'TVL по отдельным сетям в долларах США',
    }.items():
        existing = next((row for row in datasets if row['table_name'] == table), None)
        if not existing:
            result = request(bi_port, '/api/v1/dataset/', {'database': database_id, 'schema': 'analytics', 'table_name': table}, token=token, csrf=csrf)
            request(bi_port, f"/api/v1/dataset/{result['id']}", {'description': description}, token=token, csrf=csrf, method='PUT')
        if check_data:
            result = request(bi_port, '/api/v1/sqllab/execute/', {
                'database_id': database_id, 'schema': 'analytics',
                'sql': f'SELECT count() AS total FROM analytics.{table}', 'runAsync': False,
            }, token=token, csrf=csrf)
            assert result['data'][0]['total'] > 0
    print('Superset: запросы к обеим витринам выполнены' if check_data else 'Superset: витрины зарегистрированы')


def check_api():
    assert request(18000, '/health')['status'] == 'ok'
    try:
        request(18000, '/protocols')
        raise AssertionError('Разрешён анонимный доступ')
    except urllib.error.HTTPError as error:
        assert error.code == 401
    token = request(18000, '/token', {'username': 'admin', 'password': env['ADMIN_PASSWORD']}, form=True)['access_token']
    protocols = request(18000, '/protocols', token=token)
    assert protocols
    today = datetime.now(timezone.utc).date()
    dates = {'start_date': today - timedelta(days=30), 'end_date': today}
    fresh = request(18000, '/freshness', token=token)
    assert fresh['status'] == 'актуально', fresh
    assert {row['metric'] for row in fresh['coverage'] if row['protocols']} >= {'tvl', 'volume', 'fees'}
    networks = request(18000, '/chains', token=token)
    assert networks
    network = 'Ethereum' if 'Ethereum' in networks else networks[0]
    with_network = request(18000, '/protocols?' + urllib.parse.urlencode({'chain': network}), token=token)
    assert with_network
    slug = with_network[0]['slug']
    aggregate = request(18000, f'/tvl/{slug}?' + urllib.parse.urlencode(dates), token=token)
    by_network = request(18000, f'/tvl/{slug}?' + urllib.parse.urlencode(dates | {'chain': network}), token=token)
    assert aggregate['points'] and by_network['points']
    assert request(18000, '/compare?' + urllib.parse.urlencode(dates | {'slugs': slug}), token=token)['dates']
    print('Свежесть, история и показатели:', json.dumps(fresh, ensure_ascii=False))
    print(f'API: {len(protocols)} протоколов, {len(networks)} сетей, TVL по сети {network} проверен')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--configure-bi', action='store_true')
    parser.add_argument('--bi-only', action='store_true')
    parser.add_argument('--provision', action='store_true', help='Подключить витрины до окончания первой загрузки')
    options = parser.parse_args()
    if not options.bi_only and not options.provision:
        check_api()
    page = request(bi_port, '/login/', read_json=False)
    if 'Пароль' not in page or 'Вход' not in page:
        bootstrap = re.search(r'data-bootstrap="([^"]+)"', page)
        assert bootstrap and '"locale": "ru"' in html.unescape(bootstrap[1])
        pack_url = re.search(r'src="(/language_pack/ru/[^"\s]+)"', page)
        pack = request(bi_port, pack_url[1] if pack_url else '/superset/language_pack/ru/', read_json=False)
        assert 'Пароль' in pack or r'\u041f\u0430\u0440\u043e\u043b\u044c' in pack
    token = request(bi_port, '/api/v1/security/login', {
        'username': 'admin', 'password': env['ADMIN_PASSWORD'], 'provider': 'db', 'refresh': True,
    })['access_token']
    if options.configure_bi or options.provision:
        configure_bi(token, check_data=not options.provision)
    print('Superset: русская страница входа и авторизация проверены')
