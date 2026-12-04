{{ config(materialized='view') }}

SELECT f.date_key, p.name AS protocol, p.category,
       multiIf(f.metric_key = 1, 'TVL', f.metric_key = 3, 'Объём торгов', 'Комиссии') AS metric,
       f.value AS usd
FROM {{ source('warehouse', 'fct_defi_metrics') }} AS f
INNER JOIN (SELECT protocol_key, name, category FROM {{ source('warehouse', 'dim_protocol') }} FINAL) AS p
    USING (protocol_key)
WHERE f.chain_key = 0 AND f.metric_key IN (1, 3, 4)
