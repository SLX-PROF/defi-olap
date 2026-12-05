{{ config(materialized='view') }}

WITH facts AS (
    SELECT date_key, protocol_key, metric_key, chain_key, value
    FROM {{ source('warehouse', 'fct_defi_metrics') }}
    WHERE metric_key = 1 OR (
        chain_key = 0 AND metric_key IN (3, 4) AND date_key < toDate(now('UTC'))
    )
), snapshots AS (
    SELECT metric_key, chain_key, max(date_key) AS snapshot
    FROM facts
    GROUP BY metric_key, chain_key
), points AS (
    SELECT
        h.protocol_key AS protocol_key, h.metric_key AS metric_key, h.chain_key AS chain_key,
        s.snapshot AS date_key,
        maxOrNullIf(h.value, h.date_key = s.snapshot) AS usd,
        maxOrNullIf(h.value, h.date_key = subtractDays(s.snapshot, 7)) AS usd_7d,
        maxOrNullIf(h.value, h.date_key = subtractDays(s.snapshot, 30)) AS usd_30d
    FROM facts AS h
    INNER JOIN snapshots AS s USING (metric_key, chain_key)
    WHERE h.date_key IN (s.snapshot, subtractDays(s.snapshot, 7), subtractDays(s.snapshot, 30))
    GROUP BY h.protocol_key, h.metric_key, h.chain_key, s.snapshot
)
SELECT p.name AS protocol,
    multiIf(points.metric_key = 1, 'TVL', points.metric_key = 3, 'Объём торгов', 'Комиссии') AS metric,
    if(points.chain_key = 0, 'Все сети', c.chain_name) AS network,
    date_key, usd, usd_7d, usd_30d,
    usd / nullIf(usd_7d, 0) - 1 AS change_7d,
    usd / nullIf(usd_30d, 0) - 1 AS change_30d
FROM points
INNER JOIN (SELECT protocol_key, name FROM {{ source('warehouse', 'dim_protocol') }} FINAL) AS p
    USING (protocol_key)
LEFT JOIN {{ source('warehouse', 'dim_chain') }} AS c USING (chain_key)
WHERE usd IS NOT NULL AND (points.chain_key = 0 OR c.chain_name != '')
