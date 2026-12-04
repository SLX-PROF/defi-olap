{{ config(materialized='view') }}

SELECT date_key, protocol_key, chain_key, value
FROM {{ source('warehouse', 'fct_defi_metrics') }}
WHERE metric_key = 1
