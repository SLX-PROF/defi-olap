-- Измерения (Dimensions)
CREATE TABLE IF NOT EXISTS dim_protocol (
    protocol_key UInt32,
    slug String,
    name String,
    category LowCardinality(String),
    is_active UInt8,
    first_seen Date
) ENGINE = ReplacingMergeTree()
ORDER BY protocol_key;

CREATE TABLE IF NOT EXISTS dim_chain (
    chain_key UInt16,
    chain_name LowCardinality(String),
    ecosystem LowCardinality(String)
) ENGINE = MergeTree()
ORDER BY chain_key;

CREATE TABLE IF NOT EXISTS dim_date (
    date_key Date,
    year UInt16,
    month UInt8,
    week UInt8
) ENGINE = MergeTree()
ORDER BY date_key;

CREATE TABLE IF NOT EXISTS dim_metric (
    metric_key UInt8,
    metric_name LowCardinality(String),
    unit LowCardinality(String)
) ENGINE = MergeTree()
ORDER BY metric_key;

-- Факты (Facts)
CREATE TABLE IF NOT EXISTS fct_defi_metrics (
    date_key Date,
    protocol_key UInt32,
    chain_key UInt16,
    metric_key UInt8,
    value Float64,
    source_id UInt8,
    quality_flag UInt8,
    ingested_at DateTime DEFAULT now()
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(date_key)
ORDER BY (date_key, protocol_key, chain_key, metric_key)
TTL date_key + INTERVAL 5 YEAR;

CREATE TABLE IF NOT EXISTS ingestion_runs (
    time DateTime DEFAULT now(),
    ok UInt8,
    protocol_count UInt32,
    point_count UInt64
) ENGINE = MergeTree ORDER BY time TTL time + INTERVAL 30 DAY;
