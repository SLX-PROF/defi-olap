{{ config(materialized='view') }}

SELECT date_key, protocol_key, chain_key, metric_key, value, source_id, quality_flag, ingested_at
FROM {{ source('warehouse', 'fct_defi_metrics') }}
WHERE metric_key = 1
