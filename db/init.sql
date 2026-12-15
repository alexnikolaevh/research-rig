-- Runs once, on first start of an empty Postgres volume.

CREATE TABLE IF NOT EXISTS price_bars (
    symbol     TEXT        NOT NULL,
    interval   TEXT        NOT NULL,          -- '1d', '30m', '5m', '1m'
    ts         TIMESTAMPTZ NOT NULL,
    open       DOUBLE PRECISION NOT NULL,
    high       DOUBLE PRECISION NOT NULL,
    low        DOUBLE PRECISION NOT NULL,
    close      DOUBLE PRECISION NOT NULL,
    volume     BIGINT      NOT NULL DEFAULT 0,
    source     TEXT        NOT NULL,          -- 'schwab' | 'mock'
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, interval, ts)
);

CREATE TABLE IF NOT EXISTS quotes (
    id         BIGSERIAL PRIMARY KEY,
    symbol     TEXT        NOT NULL,
    ts         TIMESTAMPTZ NOT NULL,
    bid        DOUBLE PRECISION,
    ask        DOUBLE PRECISION,
    last       DOUBLE PRECISION,
    volume     BIGINT,
    source     TEXT        NOT NULL,
    raw        JSONB,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS quotes_symbol_ts ON quotes (symbol, ts DESC);
