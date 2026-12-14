# tape-deck · detailed design

[Roadmap and sprint tests](../../../ROADMAP.md) · [Portfolio](../../../README.md)

**Proposed milestone for trade-o-matic** · Revised December 13, 2026

**Ask for the crypto history you need.** Choose one Binance.US Spot pair and inclusive UTC dates. tape-deck checks local coverage, batches missing 15-minute candles and resumes after an interruption. SQL and Jupyter read the same history.

## Sprint 2 decisions

Mark chose Binance.US Spot for the project. Sprint 1 delivered the [original download workflow](https://github.com/hanegraaff/trade-o-matic/pull/3). Sprint 2 delivers the crypto download workflow. Coverage, repairs, SQL and Jupyter follow in Sprints 3–6. The first-run image shows the download form. The other previews use a synthetic BTCUSD year.

| Choice | Reason |
| --- | --- |
| Use only Binance.US Spot | [Binance.US and Binance.com are separate exchanges](https://support.binance.us/en/articles/10752232-how-to-access-an-old-binance-com-account-and-transfer-crypto-to-binance-us). A second source could fill more gaps but would mix prices and volume from different markets. A missing candle stays visible. |
| Use UTC throughout | Every full day has 96 quarter hours. Days in a local time zone can change length at daylight saving boundaries. A slot is due only once its candle has closed. |
| Start a separate private SQLite file | The original schema lacks venue identity and assumes integer volume. Reusing it could silently mix unrelated histories. Preserve the old file and reuse the single writer, planner and page checkpoints. |

```mermaid
flowchart LR
    I[Dates or gaps] --> O{What is missing?}
    S[Closed UTC intervals] --> O
    D[(Local coverage)] --> O
    O -->|Nothing| V[Show availability]
    O -->|Missing slots| P[Batch and pace requests]
    P --> A[Binance.US]
    A -->|Save new bars| D
    D --> V
```

## A first session

![First-run form layout](../../images/tape-deck/first-run.png)

With an empty store, show Pair, Start date, End date and Download. Label the dates UTC. Trim and uppercase a single exchange pair such as `BTCUSD`. Keep `BTCUSDT` distinct. Never infer a quote asset. Reject malformed input locally and show a clear error if the exchange rejects a pair.

A range with nothing due, an empty response or a failed request keeps the form, inputs and one precise explanation. Retain completed empty checks and offer an explicit retry after an empty result. Show the first saved summary in Sprint 2. From Sprint 3, open the catalog once any bars are saved, identify unfinished dates and hide pairs without bars.

```mermaid
flowchart LR
  A[First download] --> B{Any bars saved?}
  B -->|No| C[Keep inputs and show why]
  B -->|Yes| D[Catalog]
  D --> E[Select dates]
  E --> F[Download chosen dates]
  F --> D
  D --> G[SQL or Jupyter]
```

### Read a year in one screen

![Catalog with full missing days and partial days](../../images/tape-deck/catalog.png)

- Each pair has one growing history. The picker shows locally stored pairs and their complete-day counts. **Add pair** reuses the first form. Switching pairs clears the selection and updates the calendar, gaps, date fields and SQL presets.
- Show up to twelve calendar months, ending at the latest date covered by any request by default. For longer histories, page by year. Count only UTC days inside the displayed part of the tracked span. Leave space outside it blank.
- The tracked span runs from the earliest requested date through the latest requested date for a saved pair. Show unrequested holes between downloads as unchecked. Clamp expectations to elapsed, eligible bars. An open candle or future interval cannot create a gap.
- Each day contributes one cell, including weekends and holidays. Green means complete, amber stripes mean partial, and a coral square means missing. An outline marks a day that is still in progress and caught up. Hover or keyboard focus exposes the date, state and stored versus expected counts. The gap list groups consecutive wholly missing days. Each partial day has its own row.

### Choose exactly what to fetch

![Three consecutive days and one separate day selected in dark green](../../images/tape-deck/selection.png)

| Gesture | Result |
| --- | --- |
| Click a calendar date or a missing-date shortcut | Toggle that date. The form disables its date inputs and shows **Download 1 day** or **Download N days** while any dates are selected. The action is disabled when the selection has no due gaps. |
| Clear or uncheck the last date | Restore the editable date inputs and their draft values. Changing pairs or windows clears the selection. |
| Click a gap row | Clear the selection and populate the editable start and end dates with the row's inclusive bounds. The exact loaded range can retry checked absences. Editing either input restores ordinary range behavior. |
| Download range | Extend history or fill unchecked slots in a typed range. Skip saved and already checked intervals. |
| Download selected days | Check missing intervals only on the chosen dates, including prior empty results. |
| Fill all gaps | In Sprint 4, retry every missing or partial interval for the current pair in the displayed window. |

Use solid dark green `#00543c` and accessible pressed states for selected cells. Show the earliest ten UTC dates with due gaps in the visible window, with a missing-candle count and a shortcut to toggle each one. Show `...` after the results when more dates have gaps. Keep hover and keyboard counts on the calendar. A compact result reports added, already stored and unresolved candles.

The screenshots use synthetic data. Reset belongs to the preview. The shipped app starts empty. Keep visible copy to controls, dates, quantities, the legend and actionable feedback.

## How one download works

```mermaid
sequenceDiagram
    actor Mark
    participant UI as Python UI
    participant P as Download planner
    participant DB as SQLite
    participant A as Binance.US
    Mark->>UI: Select dates and submit
    UI->>P: Pair, action and dates
    P->>DB: Read expected slots and saved bars
    DB-->>P: Local coverage
    alt Nothing eligible
        P-->>UI: Already covered or not yet available
    else Work remains
        loop Each run of missing intervals
            P->>A: Request 15-minute bars
            A-->>P: Candles for a bounded time range
            P->>DB: Commit validated target bars
            Note over P,A: Finish all pages before marking empty slots
            P->>DB: Finish checked intervals for this run
        end
        P-->>UI: Added, already stored and still missing
    end
    UI->>DB: Read updated catalog
```

### How the orchestrator spends the request budget

Use the [Binance.US public candlestick endpoint](https://docs.binance.us/#get-candlestick-data) and follow its [IP limits](https://docs.binance.us/#ip-limits-rest). Keep all requests read-only and unsigned.

1. Freeze the clock at submission. For every included UTC date, enumerate quarter hours from 00:00 through 23:45 whose **end** is at or before that instant. At 10:00 UTC, 09:45 is the latest eligible start. Reject reversed or invalid dates and dates before the [API timestamp floor](https://docs.binance.us/#changelog) of 2017-01-01. Actual availability depends on the pair.
2. Subtract saved bars and, for ordinary requests, completed empty checks. Explicit gap actions may retry those checks. Do nothing over the network when nothing is due. Coalesce identical in-flight jobs. Recheck coverage on dequeue.
3. Group adjacent targets into maximal windows. Consecutive intervals across UTC midnight are adjacent. A saved bar, an unselected day or an excluded empty check breaks a run.
4. Split each window into successive pages of at most 1,000 slots. Send `GET https://api.binance.us/api/v3/klines` with `symbol`, `interval=15m`, `limit=1000` and UTC millisecond bounds. Set `startTime` to the first open on the page and `endTime` to the last open on that page plus 899,999 milliseconds. Advance by the requested slots even on a short or empty response. Only accept bars for that page. Reject a nonempty page with no matching opens so a repeated response cannot complete an unchecked range. Finish empty checks after **every** page in the window succeeds.
5. Keep the local limit of 180 attempts per rolling minute or a lower configured cap. Count pages and retries. Use the reported `X-MBX-USED-WEIGHT-1M` count and reserve one weight unit for each attempt, including requests without a response. Allow a full minute to pass after the last report if this exhausts the budget. On 429 honor `Retry-After` (default one minute when absent). On 418 stop the job and block further requests for the specified wait. Use 5-second connect and 30-second read timeouts. Retry timeouts and 5xx after 1, 2 and 4 seconds. Allow at most three retries per page. Stop on access denial or invalid input without switching sources.

| Example from the synthetic year | Target | Calls when each window fits one page |
| --- | --- | ---: |
| Repeat a completed year | Empty | 0 |
| Fill all five gap days | Oct 5–7, Nov 18 at 10:00–10:45, Nov 19 at 13:00–13:15 UTC | 3 |
| Fill Oct 5 and 7 | Two dates, leaving Oct 6 alone | 2 |
| Three consecutive missing intervals within one day | One window, only three writable slots | 1 |

A cold 365-day year takes one window and 36 pages. Measure work by counting windows, HTTP attempts (including retries), rows returned and rows inserted separately. Show the user a short result. Keep diagnostics local and free of credentials.

**Worked example.** Save BTCUSD for October 5–7, 2026. Ask for October 6–9. Of 384 eligible bars, 192 already exist. Request October 8–9 in one window. In a separate 11-day download, if the second page fails after saving the first 1,000 bars, the next submission requests the remaining 56. Repeat after completion and the whole operation stays local.

## One local database

```mermaid
flowchart LR
    S[Expected UTC slots] --> I[coverage]
    B[Saved bars] --> I
    I --> D[daily_coverage]
    D --> C[catalog]
    B --> Q[SQL and Python readers]
    I --> Q
    D --> Q
    C --> Q
```

| Public relation | Meaning and fields |
| --- | --- |
| `bars` | One row per `symbol, timestamp_utc`. Include `date_utc, time_utc, open, high, low, close, volume, fetched_at_utc`. The UTC timestamp is the bar start. |
| `coverage` | One row per eligible expected slot. Include `symbol, timestamp_utc, date_utc, time_utc, status, checked_at_utc`. |
| `daily_coverage` | Group by `symbol, date_utc`. Include `stored_bars, expected_bars, status, day_bars, evaluated_at_utc`. |
| `catalog` | One row per `symbol`. Include `source, market, interval_minutes, requested_start, requested_end, first_bar_utc, last_bar_utc, stored_bars, complete_days, partial_days, missing_days, in_progress_days, last_checked_at_utc, evaluated_at_utc`. |

Sprint 2 provides the `bars` and `coverage` relations. Sprint 3 adds the daily and catalog aggregates. Use schema version 2 with the SQLite application ID `0x54445553` in `binance-us-spot.sqlite3` in the private data directory. Keep the Sprint 1 database intact. Check the SQLite file header before opening an existing database, so recovery of a legacy database stays with its original application. The catalog identifies `Binance.US`, `spot` and 15 minutes. Store decimal prices and fractional base-asset volume as validated decimal text for lossless reads. Use numeric conversion for calculations.

Coverage is a **snapshot** at `evaluated_at_utc`. Extend due slots on catalog open and before planning. A saved bar wins. An absent interval is `unchecked` until successful completion of the window establishes `no_bar`. Both are visible gaps. A checked absence can reflect unavailable history. Never invent a price.

For days with due slots, status is `missing` at zero stored, `partial` below the due count, `in_progress` when caught up before all 96 bars are due and `complete` with all 96 saved. At 10:00 UTC, display “40 of 40 due” and the evaluation time if caught up. No daily row is due before the first candle closes.

**Failure boundary.** One writer serializes jobs. Register requested bounds and slots before fetching. Validate each page before a short transaction. Check the 12-field candle shape, aligned open and corresponding close in milliseconds. Reject malformed or non-finite decimals, inconsistent high/low and negative volume. Discard non-target data. Insert each accepted key once, along with its check time. Enforce uniqueness on symbol and UTC start. A conflict leaves the stored row and its original fetch time unchanged. Only finish empty checks after all pages for the window succeed. A crash preserves committed pages and leaves unfinished gaps retryable. Retries never replace existing prices. New queries see a coherent committed snapshot.

### Research access

![Read-only SQL editor layout](../../images/tape-deck/sql.png)

The SQL workspace offers latest prices, gap days, missing intervals and bars per day. Presets follow the pair. Gap days includes only missing and partial days. Custom SQL can span the catalog. Permit one read-only SELECT or read-only CTE over the public relations. Use a read-only SQLite connection, a restrictive authorizer, disabled extensions, a two-second execution budget and a 100-row preview with explicit truncation. Reject writes, attachment, PRAGMAs, file access and multiple statements.

```python
from trade_o_matic.market_data import read_bars, read_coverage, read_daily_coverage

prices = read_bars("BTCUSD", "2026-11-16", "2026-11-20")
days = read_daily_coverage("BTCUSD", "2026-11-16", "2026-11-20")
slots = read_coverage("BTCUSD", "2026-11-19", "2026-11-19")
```

These proposed functions return pandas DataFrames ordered by date and time. Use inclusive UTC dates. Missing history yields a partial result or an empty frame with the same columns. A second read picks up completed downloads. Each read is local. Direct SQL and the functions use the same named relations and database location. A future engine change can replace the storage adapter while keeping these names and Python signatures. Engine-specific SQL may need translation.

## Where it runs

```mermaid
flowchart TB
    Browser[Local browser] --> UI
    subgraph Compose
      UI[tape-deck · Python UI] --> W[Download worker]
      UI --> R[Read-only SQL]
      J[JupyterLab · optional] --> P[Python readers and SQL]
    end
    W -->|Historical data only| A[Binance.US]
    W -->|Write| DB[(Private SQLite directory)]
    R -->|Read| DB
    P -->|Read-only mount| DB
    J --> N[Private notebook directory]
```

One Docker Compose project runs the app on loopback. The optional research profile starts JupyterLab with token authentication, a separate writable notebook directory and read-only access to the database directory. Store both under configurable private host paths outside the image. A clean shutdown and recreation must preserve both. Keep network waits outside transactions. Use SQLite's default rollback journal, short reads and a bounded busy timeout for this first single-writer setup. This simplifies read-only mounts when the UI is stopped. [SQLite journal modes](https://www.sqlite.org/pragma.html#pragma_journal_mode) · [Read-only WAL constraints](https://sqlite.org/wal.html#read_only_databases)

Use public market data without an exchange key or token. Verify authorized access and private retention before using real data. Use only synthetic responses in tests. Exclude runtime data, secrets, logs and executed notebooks from Git and Docker build contexts. The notebook environment receives neither exchange credentials nor trading clients.

```text
apps/tape-deck/                    Python screens, server and app image
src/trade_o_matic/market_data/     UTC intervals, ingestion, SQLite adapter and readers
research/                          Jupyter image and clean example notebook
tests/                             Synthetic fixtures and discoverable acceptance tests
compose.yaml                       Local services, mounts and request budget
```

### Choices for review

| Decision | Reason |
| --- | --- |
| SQLite now, replaceable readers later | An indexed transaction updates prices and checks together. DuckDB over Parquet remains attractive for broad scans but adds file coordination for small repairs. A server database adds a service to operate. |
| Python UI using NiceGUI | Its Python event handlers can receive modifier keys. A form-only UI would need a separate calendar component. Test Ctrl and Command behavior on actual browser events. [Event documentation](https://nicegui.io/documentation/generic_events) |
| Literal Binance.US Spot pairs | Each base and quote combination has its own history. Show the original prices and volume. Preserve the first saved value for each interval, with no historical revision replay. |
| Shared Python package, optional Jupyter service | Other trade-o-matic tools can read prices without starting the web app. Reuse the public views and Python reader tests when storage changes. |

The milestone covers the current local dataset. Historical “as known at” reconstruction would need a separate design. A private smoke test with one past UTC day must pass before calling the Binance.US integration verified. If data access or storage rights are pending, report fixture results and keep that check open. Strategy execution, backtesting, broker connectivity and cloud storage are separate product decisions.
