"""Загрузка и атомарная публикация дневных снимков DeFi Llama."""
import logging
import math
import os
import argparse
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import clickhouse_connect
from ingestion.defillama_adapter import DefiLlamaAdapter

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("pipeline")
FACTS = ("date_key", "protocol_key", "chain_key", "metric_key", "value", "source_id", "quality_flag")
LIVE = "fct_defi_metrics"
STAGE = "fct_defi_metrics_loading"


def normalize_history(points, key, chain=0, metric=1):
    daily = {}
    for point in sorted(points, key=lambda item: item["date"]):
        value = float(point["totalLiquidityUSD"])
        if value < 0 or not math.isfinite(value):
            raise ValueError("Недопустимое значение показателя")
        day = datetime.fromtimestamp(point["date"], timezone.utc).date()
        if day > datetime.now(timezone.utc).date():
            raise ValueError("Дата показателя в будущем")
        daily[day] = (day, key, chain, metric, value, 1, 1)
    return list(daily.values())


def retain_raw(directory, days):
    cutoff = datetime.now(timezone.utc).date() - timedelta(days=days)
    for path in Path(directory).rglob("*.json*"):
        if not path.name.endswith((".json", ".json.gz")):
            continue
        try:
            file_day = datetime.strptime(path.name.split(".", 1)[0], "%Y-%m-%d").date()
        except ValueError:
            continue
        if file_day < cutoff:
            path.unlink()


def allocate(name, registry, owners, initial, maximum):
    if name not in registry:
        key = initial
        while key in owners:
            key = key % maximum + 1
            if key == initial:
                raise RuntimeError("Закончились идентификаторы")
        registry[name] = key
        owners[key] = name
    return registry[name]


def collect(ch, adapter):
    protocols = sorted(
        (p for p in adapter.fetch_protocols() if p.get("category") != "CEX" and p.get("slug") and (p.get("tvl") or 0) > 0),
        key=lambda p: p["tvl"], reverse=True,
    )
    selected = protocols[:int(os.environ.get("MAX_PROTOCOLS", "10"))]
    if not selected:
        raise ValueError("Источник вернул пустой список протоколов")
    coverage = {kind: adapter.metric_coverage(kind) for kind in ("volume", "fees")}
    desired_dex_count = int(os.environ.get("MIN_DEX_PROTOCOLS", "3"))
    selected_slugs = {protocol["slug"] for protocol in selected}
    dex_count = len(selected_slugs & coverage["volume"])
    for protocol in protocols:
        if dex_count >= desired_dex_count:
            break
        slug = protocol["slug"]
        if slug in coverage["volume"] and slug not in selected_slugs:
            selected.append(protocol)
            selected_slugs.add(slug)
            dex_count += 1
    existing = {row[0]: row[1:] for row in ch.query(
        "SELECT slug, protocol_key, first_seen FROM dim_protocol FINAL"
    ).result_rows}
    protocol_ids = {slug: fields[0] for slug, fields in existing.items()}
    protocol_owners = {key: slug for slug, key in protocol_ids.items()}
    chain_ids = dict(ch.query("SELECT chain_name, chain_key FROM dim_chain").result_rows)
    known_chains = set(chain_ids)
    chain_owners = {key: name for name, key in chain_ids.items()}
    today = datetime.now(timezone.utc).date()
    cutoff = today - timedelta(days=1827)
    rows, dimensions = [], []
    for protocol in selected:
        slug = protocol["slug"]
        key = allocate(slug, protocol_ids, protocol_owners, zlib.crc32(slug.encode()) or 1, 2**32 - 1)
        payload = adapter.fetch_tvl_history(slug)
        aggregate = normalize_history(payload["tvl"], key)
        if not aggregate or max(row[0] for row in aggregate) < today - timedelta(days=3):
            raise ValueError(f"{slug}: история TVL пуста или устарела")
        rows.extend(aggregate)
        for network in dict.fromkeys(payload.get("chains") or []):
            points = (payload.get("chainTvls") or {}).get(network, {}).get("tvl") or []
            if points:
                chain = allocate(network, chain_ids, chain_owners, zlib.crc32(network.encode()) % 65535 + 1, 65535)
                rows.extend(normalize_history(points, key, chain))
        for kind, metric in (("volume", 3), ("fees", 4)):
            if slug not in coverage[kind]:
                continue
            chart = adapter.fetch_daily_metric(slug, kind)
            points = ({"date": stamp, "totalLiquidityUSD": value} for stamp, value in chart if value is not None)
            rows.extend(normalize_history(points, key, metric=metric))
        first_seen = existing.get(slug, (key, today))[1]
        dimensions.append((key, slug, protocol["name"], protocol.get("category") or "Без категории", 1, first_seen))
        log.info("Получены данные %s", slug)
        time.sleep(0.35)
    new_chains = [(key, name, "") for name, key in chain_ids.items() if name not in known_chains]
    return [row for row in rows if row[0] >= cutoff], dimensions, new_chains


def publish(ch, rows, dimensions, new_chains):
    updated_series = sorted({(row[1], row[2], row[3]) for row in rows})
    ch.command(f"CREATE TABLE IF NOT EXISTS {STAGE} AS {LIVE}")
    ch.command(f"TRUNCATE TABLE {STAGE}")
    ch.command(
        f"INSERT INTO {STAGE} SELECT * FROM {LIVE} "
        "WHERE (protocol_key, chain_key, metric_key) NOT IN {series:Array(Tuple(UInt32, UInt16, UInt8))}",
        parameters={"series": updated_series},
    )
    ch.insert(STAGE, rows, column_names=FACTS)
    if new_chains:
        ch.insert("dim_chain", new_chains, column_names=("chain_key", "chain_name", "ecosystem"))
    if dimensions:
        ch.insert("dim_protocol", dimensions, column_names=("protocol_key", "slug", "name", "category", "is_active", "first_seen"))
    ch.command(f"EXCHANGE TABLES {LIVE} AND {STAGE}")


def run():
    import fcntl

    adapter = DefiLlamaAdapter()
    with (Path(adapter.raw_data_dir) / ".pipeline.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        refresh(adapter)


def refresh(adapter):
    retain_raw(adapter.raw_data_dir, 14)
    with clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"],
        username=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"],
    ) as ch:
        try:
            rows, dimensions, chains = collect(ch, adapter)
            publish(ch, rows, dimensions, chains)
        except Exception:
            ch.insert("ingestion_runs", [(0, 0, 0)], column_names=("ok", "protocol_count", "point_count"))
            raise
        ch.insert("ingestion_runs", [(1, len(dimensions), len(rows))], column_names=("ok", "protocol_count", "point_count"))
        log.info("Снимок опубликован: %d протоколов, %d точек", len(dimensions), len(rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Загрузить один снимок")
    args = parser.parse_args()
    if args.once:
        run()
        return
    while True:
        try:
            run()
        except Exception:
            log.exception("Загрузка прервана. Повтор через 15 минут")
            time.sleep(900)
        else:
            time.sleep(int(os.environ.get("PIPELINE_INTERVAL", "86400")))


if __name__ == "__main__":
    main()
