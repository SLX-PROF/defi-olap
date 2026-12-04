"""Сверка записей TVL с последним сохранённым ответом DeFi Llama."""
from contextlib import closing
import gzip
import json
import os
from pathlib import Path

import clickhouse_connect
from pipeline import normalize_history


directory = Path("data/raw/defillama/protocol_aave-v3")
snapshot = max(directory.glob("*.json*"), key=lambda path: path.name)
read = gzip.open if snapshot.name.endswith(".gz") else open
with read(snapshot, "rt", encoding="utf-8") as file:
    source = json.load(file)
assert "Ethereum" in source["chains"]

with closing(clickhouse_connect.get_client(
    host=os.environ["CLICKHOUSE_HOST"],
    username=os.environ["CLICKHOUSE_USER"],
    password=os.environ["CLICKHOUSE_PASSWORD"],
)) as ch:
    [(key,)] = ch.query("SELECT protocol_key FROM dim_protocol FINAL WHERE slug = 'aave-v3'").result_rows
    [(network,)] = ch.query("SELECT chain_key FROM dim_chain WHERE chain_name = 'Ethereum'").result_rows
    for chain, points in ((0, source["tvl"]), (network, source["chainTvls"]["Ethereum"]["tvl"])):
        expected = {row[0]: row[4] for row in normalize_history(points, key, chain)}
        actual = dict(ch.query(
            "SELECT date_key, value FROM fct_defi_metrics "
            "WHERE protocol_key = {protocol:UInt32} AND chain_key = {chain:UInt16} AND metric_key = 1 "
            "ORDER BY date_key DESC LIMIT 30",
            parameters={"protocol": key, "chain": chain},
        ).result_rows)
        assert len(actual) == 30 and all(expected.get(day) == value for day, value in actual.items())
print("Aave V3: по 30 дневных значений общего TVL и Ethereum совпадают с DeFi Llama")
