SELECT date_key, protocol_key, chain_key, metric_key
FROM {{ source('warehouse', 'fct_defi_metrics') }}
GROUP BY date_key, protocol_key, chain_key, metric_key
HAVING count() > 1
