{{ config(materialized='view') }}

SELECT slug, name, category, is_active
FROM {{ source('warehouse', 'dim_protocol') }} FINAL
