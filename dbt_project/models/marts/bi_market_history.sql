{{ config(materialized='view') }}

SELECT date_key, protocol, category, metric, 'Все сети' AS network, usd
FROM {{ ref('bi_metrics_daily') }}
WHERE metric = 'TVL' OR date_key < toDate(now('UTC'))
UNION ALL
SELECT date_key, protocol, '' AS category, 'TVL' AS metric, network, usd
FROM {{ ref('bi_tvl_by_chain') }}
