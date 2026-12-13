BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS requested_ranges (
    symbol TEXT PRIMARY KEY,
    requested_start TEXT NOT NULL,
    requested_end TEXT NOT NULL,
    evaluated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expected_slots (
    symbol TEXT NOT NULL REFERENCES requested_ranges(symbol),
    timestamp_utc TEXT NOT NULL,
    session_date TEXT NOT NULL,
    time_et TEXT NOT NULL,
    session_bars INTEGER NOT NULL,
    calendar_version TEXT NOT NULL,
    checked_at_utc TEXT,
    PRIMARY KEY (symbol, timestamp_utc)
);

CREATE INDEX IF NOT EXISTS expected_slots_by_date ON expected_slots (symbol, session_date);

CREATE TABLE IF NOT EXISTS bars (
    symbol TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    session_date TEXT NOT NULL,
    time_et TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    fetched_at_utc TEXT NOT NULL,
    PRIMARY KEY (symbol, timestamp_utc),
    FOREIGN KEY (symbol, timestamp_utc) REFERENCES expected_slots(symbol, timestamp_utc)
);

CREATE VIEW IF NOT EXISTS coverage AS
SELECT e.symbol, e.timestamp_utc, e.session_date, e.time_et,
       CASE WHEN b.timestamp_utc IS NOT NULL THEN 'stored'
            WHEN e.checked_at_utc IS NOT NULL THEN 'no_bar'
            ELSE 'unchecked' END AS status,
       e.checked_at_utc
FROM expected_slots AS e
LEFT JOIN bars AS b USING (symbol, timestamp_utc);

PRAGMA user_version = 1;
COMMIT;
