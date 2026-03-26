-- SentimentPulse — TimescaleDB schema
-- Apply with: psql $DATABASE_URL -f V1__create_sentiment_events.sql
-- (or mount into TimescaleDB container and run on first start)

-- sentiment_events hypertable — exact schema from spec Section 4.2
CREATE TABLE IF NOT EXISTS sentiment_events (
    time             TIMESTAMPTZ      NOT NULL,   -- = publishedAt
    ticker           TEXT             NOT NULL,
    company          TEXT             NOT NULL,
    sector           TEXT             NOT NULL,
    source           TEXT             NOT NULL,
    headline         TEXT             NOT NULL,
    sentiment        TEXT             NOT NULL,   -- positive | negative | neutral
    sentiment_score  DOUBLE PRECISION NOT NULL,   -- range [-1.0, +1.0]
    prob_positive    DOUBLE PRECISION NOT NULL,
    prob_negative    DOUBLE PRECISION NOT NULL,
    prob_neutral     DOUBLE PRECISION NOT NULL,
    model_version    TEXT             NOT NULL,
    processed_at     TIMESTAMPTZ      NOT NULL,
    CONSTRAINT pk_sentiment PRIMARY KEY (time, ticker, source)
);

-- Hypertable: 1-day chunks, space-partitioned by ticker (4 partitions)
SELECT create_hypertable(
    'sentiment_events', 'time',
    partitioning_column => 'ticker',
    number_partitions   => 4,
    if_not_exists       => TRUE
);

-- Index for per-ticker time-range queries (drives /history endpoint)
CREATE INDEX IF NOT EXISTS idx_sentiment_ticker_time
    ON sentiment_events (ticker, time DESC);

-- Index for sector-level queries (/sector/{sector} endpoint)
CREATE INDEX IF NOT EXISTS idx_sentiment_sector_time
    ON sentiment_events (sector, time DESC);

-- Continuous aggregate: hourly average sentiment per ticker
-- Used by /history (1h resolution) and /sector endpoints
CREATE MATERIALIZED VIEW IF NOT EXISTS sentiment_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', time) AS bucket,
    ticker,
    sector,
    AVG(sentiment_score)                                      AS avg_sentiment,
    COUNT(*)                                                  AS article_count,
    SUM(CASE WHEN sentiment = 'positive' THEN 1 ELSE 0 END)  AS positive_count,
    SUM(CASE WHEN sentiment = 'negative' THEN 1 ELSE 0 END)  AS negative_count
FROM   sentiment_events
GROUP BY bucket, ticker, sector
WITH NO DATA;

-- Refresh policy: materialise new data every 30 minutes
SELECT add_continuous_aggregate_policy(
    'sentiment_hourly',
    start_offset => INTERVAL '3 hours',
    end_offset   => INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes',
    if_not_exists => TRUE
);

-- Compression: chunks older than 7 days
SELECT add_compression_policy(
    'sentiment_events',
    INTERVAL '7 days',
    if_not_exists => TRUE
);
