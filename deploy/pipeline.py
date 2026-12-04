"""Small-VPS scheduler: real TVL only; no fabricated APR/volume/chain data."""
import logging
import math
import os
import time
from datetime import datetime, timezone
import zlib

import clickhouse_connect
from ingestion.defillama_adapter import DefiLlamaAdapter

logging.basicConfig(level=logging.INFO)
log = logging.getLogger('pipeline')


def normalize_history(points, key):
    daily = {}
    for point in sorted(points, key=lambda item: item['date']):
        value = float(point['totalLiquidityUSD'])
        if value < 0 or not math.isfinite(value):
            raise ValueError('Invalid TVL')
        day = datetime.fromtimestamp(point['date'], timezone.utc).date()
        daily[day] = (day, key, 0, 1, value, 1, 1)
    return list(daily.values())


def run():
    ch = clickhouse_connect.get_client(
        host=os.environ['CLICKHOUSE_HOST'],
        username=os.environ['CLICKHOUSE_USER'],
        password=os.environ['CLICKHOUSE_PASSWORD'],
    )
    try:
        adapter = DefiLlamaAdapter()
        protocols = sorted(
            (p for p in adapter.fetch_protocols() if p.get('category') != 'CEX' and p.get('slug') and (p.get('tvl') or 0) > 0),
            key=lambda p: p.get('tvl') or 0, reverse=True,
        )
        selected = protocols[:int(os.environ.get('MAX_PROTOCOLS', '10'))]
        existing = dict(ch.query('SELECT slug, protocol_key FROM dim_protocol FINAL').result_rows)
        used = {value: key for key, value in existing.items()}
        failures = []
        for protocol in selected:
            slug = protocol['slug']
            key = existing.get(slug, zlib.crc32(slug.encode()))
            if key in used and used[key] != slug:
                raise RuntimeError('Protocol ID collision')
            used[key] = slug
            try:
                payload = adapter.fetch_tvl_history(slug)
                points = payload['tvl']
                if not points:
                    raise ValueError('Empty history')
                rows = normalize_history(points, key)
                ch.insert('dim_protocol', [(key, slug, protocol['name'], protocol.get('category') or 'Unknown', 1, datetime.now(timezone.utc).date())], column_names=['protocol_key','slug','name','category','is_active','first_seen'])
                # This deployment has a single writer. Await deletion before replacement.
                ch.command('ALTER TABLE fct_defi_metrics DELETE WHERE protocol_key = {pk:UInt32} AND metric_key = 1 SETTINGS mutations_sync=2', parameters={'pk': key})
                ch.insert('fct_defi_metrics', rows, column_names=['date_key','protocol_key','chain_key','metric_key','value','source_id','quality_flag'])
                log.info('Loaded %s: %d points', slug, len(rows))
            except Exception:
                failures.append(slug)
                log.exception('Failed: %s', slug)
            time.sleep(1)
        if failures:
            raise RuntimeError(f'Partial pipeline failure: {failures}')
        log.info('Pipeline complete: %d protocols', len(selected))
    finally:
        ch.close()


if __name__ == '__main__':
    while True:
        try:
            run()
        except Exception:
            log.exception('Pipeline failed; retry in 15 minutes')
            time.sleep(900)
        else:
            time.sleep(int(os.environ.get('PIPELINE_INTERVAL', '86400')))
