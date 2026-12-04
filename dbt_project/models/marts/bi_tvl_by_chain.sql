{{ config(materialized='view') }}

SELECT f.date_key, p.name AS protocol, c.chain_name AS network, f.value AS usd
FROM {{ ref('fct_tvl_daily') }} AS f
INNER JOIN (SELECT protocol_key, name FROM {{ source('warehouse', 'dim_protocol') }} FINAL) AS p
    USING (protocol_key)
INNER JOIN {{ source('warehouse', 'dim_chain') }} AS c USING (chain_key)
WHERE f.chain_key != 0
