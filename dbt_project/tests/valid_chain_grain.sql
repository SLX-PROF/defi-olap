SELECT f.date_key, f.protocol_key, f.chain_key, f.metric_key
FROM {{ source('warehouse', 'fct_defi_metrics') }} AS f
WHERE f.chain_key != 0
  AND (f.metric_key != 1
       OR f.chain_key NOT IN (SELECT chain_key FROM {{ source('warehouse', 'dim_chain') }}))
