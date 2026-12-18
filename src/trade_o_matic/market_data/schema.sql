BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS requested_ranges (
    symbol TEXT PRIMARY KEY,
    requested_start TEXT NOT NULL,
    requested_end TEXT NOT NULL,
    evaluated_at_utc TEXT NOT NULL,
    source TEXT NOT NULL,
    market TEXT NOT NULL,
    feed TEXT NOT NULL,
    adjustment TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expected_slots (
    symbol TEXT NOT NULL REFERENCES requested_ranges(symbol),
    timestamp_utc TEXT NOT NULL,
    session_date TEXT NOT NULL,
    time_utc TEXT NOT NULL,
    day_bars INTEGER NOT NULL CHECK (day_bars > 0),
    checked_at_utc TEXT,
    PRIMARY KEY (symbol, timestamp_utc)
);

CREATE INDEX IF NOT EXISTS expected_slots_by_date ON expected_slots (symbol, session_date);

CREATE TABLE IF NOT EXISTS bars (
    symbol TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    session_date TEXT NOT NULL,
    time_utc TEXT NOT NULL,
    open TEXT NOT NULL,
    high TEXT NOT NULL,
    low TEXT NOT NULL,
    close TEXT NOT NULL,
    volume INTEGER NOT NULL,
    fetched_at_utc TEXT NOT NULL,
    PRIMARY KEY (symbol, timestamp_utc),
    FOREIGN KEY (symbol, timestamp_utc) REFERENCES expected_slots(symbol, timestamp_utc)
);

CREATE VIEW IF NOT EXISTS coverage AS
SELECT e.symbol, e.timestamp_utc, e.session_date, e.time_utc,
       CASE WHEN b.timestamp_utc IS NOT NULL THEN 'stored'
            WHEN e.checked_at_utc IS NOT NULL THEN 'no_bar'
            ELSE 'unchecked' END AS status,
       e.checked_at_utc
FROM expected_slots AS e
LEFT JOIN bars AS b USING (symbol, timestamp_utc);

CREATE VIEW IF NOT EXISTS daily_coverage AS
WITH counts AS (
    SELECT e.symbol, e.session_date, COUNT(*) AS expected_bars,
           SUM(c.status = 'stored') AS stored_bars, MAX(e.day_bars) AS day_bars
    FROM coverage AS c JOIN expected_slots AS e USING (symbol, timestamp_utc)
    GROUP BY e.symbol, e.session_date
)
SELECT counts.symbol, counts.session_date, stored_bars, expected_bars,
       CASE WHEN stored_bars = 0 THEN 'missing'
            WHEN stored_bars < expected_bars THEN 'partial'
            WHEN expected_bars < day_bars THEN 'in_progress'
            ELSE 'complete' END AS status,
       day_bars, requested_ranges.evaluated_at_utc
FROM counts
JOIN requested_ranges USING (symbol);

CREATE VIEW IF NOT EXISTS catalog AS
WITH prices AS (
    SELECT symbol, MIN(timestamp_utc) AS first_bar_utc, MAX(timestamp_utc) AS last_bar_utc,
           COUNT(*) AS stored_bars
    FROM bars
    GROUP BY symbol
), days AS (
    SELECT symbol, SUM(status = 'complete') AS complete_days, SUM(status = 'partial') AS partial_days,
           SUM(status = 'missing') AS missing_days, SUM(status = 'in_progress') AS in_progress_days
    FROM daily_coverage
    GROUP BY symbol
), checks AS (
    SELECT symbol, MAX(checked_at_utc) AS last_checked_at_utc
    FROM expected_slots
    GROUP BY symbol
)
SELECT prices.symbol, requested_ranges.source, requested_ranges.market, 15 AS interval_minutes,
       requested_start, requested_end, first_bar_utc, last_bar_utc, stored_bars,
       complete_days, partial_days, missing_days, in_progress_days, last_checked_at_utc, evaluated_at_utc, requested_ranges.feed, requested_ranges.adjustment
FROM prices
JOIN requested_ranges USING (symbol)
JOIN days USING (symbol)
JOIN checks USING (symbol);

PRAGMA application_id = 0x54444551;
PRAGMA user_version = 3;
COMMIT;
