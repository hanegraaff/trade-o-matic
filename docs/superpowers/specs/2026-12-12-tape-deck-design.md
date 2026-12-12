# tape-deck · detailed design

[Roadmap and sprint tests](../../../ROADMAP.md) · [Portfolio](../../../README.md)

**Proposed milestone for trade-o-matic** · December 12, 2026

**Ask for the history you need.** tape-deck orchestrates the work between a local database and Alpaca. A person chooses a ticker and dates. The app decides what is due, what can be reused, which gaps fit into one request and where to resume after an interruption. SQL and Jupyter always read the same local history.

```mermaid
flowchart LR
    I[Dates or gaps] --> O{What is missing?}
    S[Exchange schedule] --> O
    D[(Local coverage)] --> O
    O -->|Nothing| V[Show availability]
    O -->|Missing slots| P[Batch and pace requests]
    P --> A[Alpaca]
    A -->|Save new bars| D
    D --> V
```

## A first session

![First launch with just a ticker, two dates and Download](../../images/tape-deck/first-run.png)

With an empty store, show one form. The ticker identifies what to fetch. Start and end are inclusive U.S. Eastern dates. The first successful save opens the catalog. A closed range, empty response or failed request keeps the form, inputs and one precise explanation. Hide symbols without any bars. Retain completed empty checks for repeat requests and offer an explicit retry after an empty result. A partially completed download with committed bars opens the catalog and identifies unfinished dates.

```mermaid
flowchart LR
  A[First download] --> B{Any bars saved?}
  B -->|No| C[Keep inputs and show why]
  B -->|Yes| D[Catalog]
  D --> E[Select dates]
  E --> F[Fill gaps]
  F --> D
  D --> G[SQL or Jupyter]
```

### Read a year in one screen

![Catalog with full missing days and partial sessions](../../images/tape-deck/catalog.png)

- Each U.S. stock or ETF has one growing history. The picker shows locally stored symbols and their complete-day counts. **Add symbol** reuses the first form. Switching symbols clears the selection and updates the calendar, gaps, date fields and SQL presets.
- Show up to twelve calendar months, ending at the latest date covered by any request by default. For longer histories, page by year. Count only sessions inside the displayed part of the tracked span. Blank space outside it is distinct from a closed-market dash.
- The tracked span runs from the earliest requested date through the latest requested date for a saved symbol. Show unrequested holes between downloads as unchecked. Clamp expectations to elapsed, eligible bars. A future interval or a bar still within the feed delay cannot create a gap.
- Each regular session contributes one cell. Green means complete, amber stripes mean partial, and a coral square means missing. An outline marks an in-progress session that is caught up. A dash means **Market closed** and has no action. Hover or keyboard focus exposes the date, state and stored versus expected counts. The gap list groups consecutive wholly missing trading days. Each partial day has its own row.

### Choose exactly what to fetch

![Three consecutive days and one separate day selected in dark green](../../images/tape-deck/selection.png)

| Gesture | Result |
| --- | --- |
| Click a trading day | Select it alone. Show its date, saved bars and missing 15-minute intervals next to **Fill gaps**. |
| Ctrl-click or ⌘-click | Add or remove that date. Show **4 days selected** for four dates. Selection sends zero provider requests. |
| Click a gap row | Select the date or the entire group. Adjust dates with the same modifier keys, or clear to enter a custom range. |
| Clear | Restore the range form. Changing tickers also clears pending work. |
| Download range | Extend history or fill unchecked slots in the chosen dates. Skip saved and already checked intervals. |
| Fill all gaps | Retry every missing or partial interval for this symbol in the displayed window, including prior empty results. Disable when complete. |
| Fill gaps | Check only the missing intervals on the selected days, including prior empty results. Disable when no selected interval is missing. |

Use deeper green `#00543c` and 19 px height on the 17 px desktop grid. Join adjacent selected dates within a row, break at unselected or closed dates and keep the grid fixed. Selection uses solid fill without checkmarks. Accessible names and pressed state carry the same information. Touch toggles dates. A compact result reports added, already stored and unresolved counts. A remaining gap links back to the day.

The screenshots use synthetic data. Reset belongs to the preview. The shipped app starts empty. Keep visible copy to controls, dates, quantities, the legend, one shortcut hint and actionable feedback.

## How one download works

```mermaid
sequenceDiagram
    actor Mark
    participant UI as Python UI
    participant P as Download planner
    participant DB as SQLite
    participant A as Alpaca
    Mark->>UI: Select dates and submit
    UI->>P: Symbol, action and dates
    P->>DB: Read expected slots and saved bars
    DB-->>P: Local coverage
    alt Nothing eligible
        P-->>UI: Already covered or not yet available
    else Work remains
        loop Each run of missing intervals
            P->>A: Request 15-minute bars
            A-->>P: Page and optional next token
            P->>DB: Commit validated target bars
            Note over P,A: Follow every token before marking empty slots
            P->>DB: Finish checked intervals for this run
        end
        P-->>UI: Added, already stored and still missing
    end
    UI->>DB: Read updated catalog
```

### How the orchestrator spends the request budget

Alpaca Basic currently allows 200 historical calls per minute. Its historical consolidated feed requires an end time at least 15 minutes old. A page can contain up to 10,000 bars in total, and even a short page can have a continuation token. [Basic limits](https://docs.alpaca.markets/us/docs/about-market-data-api) · [Historical SIP access](https://docs.alpaca.markets/us/docs/market-data-faq) · [Bars API](https://docs.alpaca.markets/us/reference/stockbars)

1. Freeze the clock at submission. Build local 15-minute slots from exchange open through close, excluding close itself. An interval qualifies when its end is at or before the current time minus 15 minutes. At 10:00 ET, the first eligible session bar starts at 09:30. Use UTC for requests and storage.
2. Find every eligible interval inside the submitted dates or selection. Subtract stored bars. For an ordinary range, also subtract completed checks that returned no bar. Explicit gap actions may retry those empty checks. A request with nothing due takes **zero provider calls**. Coalesce identical in-flight jobs. When any queued job starts, recheck coverage against the latest commits.
3. Scan the exchange schedule in order. Group adjacent target slots into the fewest windows that span no saved or excluded regular-session slot. A Friday close and the next Monday open are adjacent. A saved bar, an unselected trading day or an excluded empty check breaks a run. Alpaca's bounds are inclusive. Request from the first start through one microsecond before the last target end. Discard extended-hours rows and any response outside the exact target set.
4. Use `GET https://data.alpaca.markets/v2/stocks/bars` with one ticker, `timeframe=15Min`, `feed=sip`, `adjustment=raw`, `asof=-`, `sort=asc` and `limit=10000`. Continue with the same parameters and each `next_page_token` until absent. Reject repeated tokens. Count pages and retries against a single rolling budget.
5. Cap the app at 180 requests per rolling minute by default, honoring lower configured or server limits. Default to a 5-second connection timeout and a 30-second read timeout. On 429 wait for the provider reset or Retry-After. If neither is available, wait one minute. On a timeout or 5xx, retry after 1, 2 and 4 seconds. Bound all retries to three per page. Treat authentication, entitlement and invalid input as actionable errors. Never switch feed silently.

| Example from the synthetic year | Target | Calls when each window fits one page |
| --- | --- | ---: |
| Repeat a completed year | Empty | 0 |
| Fill all five gap days | Oct 5–7, Nov 18 at 10:00–10:45, Nov 19 at 13:00–13:15 ET | 3 |
| Fill Oct 5 and 7 | Two dates, leaving Oct 6 alone | 2 |
| Three consecutive missing intervals within one day | One window, only three writable slots | 1 |

A cold year takes one paginated window. The provider decides how many pages it needs. Measure work by counting windows, HTTP attempts (including retries), rows returned and rows inserted separately. Show the user a short result. Keep diagnostics local and free of credentials.

**Worked example.** Suppose NVDA is saved for October 5–7, 2026. Ask for October 6–9. Of 104 eligible bars, 52 already exist. Request October 8–9 in a single window. If a page saves the first 26 and the next page fails, the next submission starts at October 9. Repeat after completion and the whole operation stays local.

## One local database

```mermaid
flowchart LR
    S[Expected session slots] --> I[coverage]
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
| `bars` | One row per `symbol, timestamp_utc`. Include `session_date, time_et, open, high, low, close, volume, fetched_at_utc`. The UTC timestamp is the bar start. |
| `coverage` | One row per eligible expected slot. Include `symbol, timestamp_utc, session_date, time_et, status, checked_at_utc`. |
| `daily_coverage` | Group by `symbol, session_date`. Include `stored_bars, expected_bars, status, session_bars, evaluated_at_utc`. |
| `catalog` | One row per `symbol`. Include `source, feed, adjustment, interval_minutes, requested_start, requested_end, first_bar_utc, last_bar_utc, stored_bars, complete_days, partial_days, missing_days, in_progress_days, last_checked_at_utc, evaluated_at_utc`. |

Coverage is a **snapshot**. When the app is off, SQL and Jupyter still show what was eligible at `evaluated_at_utc`. At 10:00 ET on a normal day, one of 26 bars is due. Show “1 of 1 due” with the evaluation time and label the session `in_progress` until all 26 are due. Count the day as complete only once all 26 exist. A shortfall against the due count is already a gap.

Keep an internal schedule of expected slots and completed checks. Extend the schedule as delayed intervals become eligible on catalog open and before planning. Left-join bars to it. A stored row wins. An absent interval is `unchecked` until a successful final page establishes `no_bar`. No trades can be a legitimate reason for absence. Both states are visible gaps. For dates with eligible slots, daily status is `missing` at zero stored, `partial` below `expected_bars`, `in_progress` when caught up before the full session is due and `complete` when all `session_bars` exist. Closed dates have zero expected slots and no daily row. Never fabricate a price.

Use the local exchange schedule in New York time, including daylight saving, exceptional closures and early closes. A full session has 26 bars. A 13:00 close has 14. Record the calendar version used to generate slots. [Exchange schedules](https://pypi.org/project/exchange_calendars/) · [NYSE holiday and early-close calendar](https://ir.theice.com/press/news-details/2024/NYSE-Group-Announces-2025-2026-and-2027-Holiday-and-Early-Closings-Calendar/default.aspx)

**Failure boundary.** One writer serializes jobs. Register requested bounds and slots before fetching. Validate each page before a short transaction. Reject invalid timestamps, non-finite prices, inconsistent high/low or negative volume. Discard non-target data. Insert each accepted key once, along with its check time. Enforce uniqueness on symbol and UTC start. A conflict leaves the stored row and its original fetch time unchanged. Only finish empty checks after all pages for the window succeed. A crash preserves committed pages and leaves unfinished gaps retryable. Retries never replace existing prices. New queries see a coherent committed snapshot.

### Research access

![Read-only SQL editor showing NVDA gap days](../../images/tape-deck/sql.png)

The SQL workspace offers latest prices, gap days, missing intervals and bars per day. Presets follow the ticker. Gap days includes only missing and partial days. Custom SQL can span the catalog. Permit one read-only SELECT or read-only CTE over the public relations. Use a read-only SQLite connection, a restrictive authorizer, disabled extensions, a two-second execution budget and a 100-row preview with explicit truncation. Reject writes, attachment, PRAGMAs, file access and multiple statements.

```python
from trade_o_matic.market_data import read_bars, read_coverage, read_daily_coverage

prices = read_bars("NVDA", "2026-11-16", "2026-11-20")
days = read_daily_coverage("NVDA", "2026-11-16", "2026-11-20")
slots = read_coverage("NVDA", "2026-11-19", "2026-11-19")
```

These proposed functions return pandas DataFrames ordered by date and time. Use inclusive Eastern dates. Missing history yields a partial result or an empty frame with the same columns. A second read picks up completed downloads. Each read is local. Direct SQL and the functions use the same named relations and database location. A future engine change can replace the storage adapter while keeping these names and Python signatures. Engine-specific SQL may need translation.

## Where it runs

```mermaid
flowchart TB
    Browser[Local browser] --> UI
    subgraph Compose
      UI[tape-deck · Python UI] --> W[Download worker]
      UI --> R[Read-only SQL]
      J[JupyterLab · optional] --> P[Python readers and SQL]
    end
    W -->|Historical data only| A[Alpaca]
    W -->|Write| DB[(Private SQLite directory)]
    R -->|Read| DB
    P -->|Read-only mount| DB
    J --> N[Private notebook directory]
```

One Docker Compose project runs the app on loopback. The optional research profile starts JupyterLab with token authentication, a separate writable notebook directory and read-only access to the database directory. Store both under configurable private host paths outside the image. A clean shutdown and recreation must preserve both. Keep network waits outside transactions. Use SQLite's default rollback journal, short reads and a bounded busy timeout for this first single-writer setup. This simplifies read-only mounts when the UI is stopped. [SQLite journal modes](https://www.sqlite.org/pragma.html#pragma_journal_mode) · [Read-only WAL constraints](https://sqlite.org/wal.html#read_only_databases)

Only the downloader gets a data-only credential via a runtime secret. The proposed adapter accepts a pre-issued OAuth token scoped to `data`. Verify the account supports this path and permits the intended private retention before using real data. Fixture tests run without keys. Exclude runtime data, secrets, logs and executed notebooks from Git and Docker build contexts. The notebook environment receives neither credentials nor trading clients. [Alpaca scopes](https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api)

```text
apps/tape-deck/                    Python screens, server and app image
src/trade_o_matic/market_data/     Calendar, ingestion, SQLite adapter and readers
research/                          Jupyter image and clean example notebook
tests/                             Synthetic fixtures and discoverable acceptance tests
compose.yaml                       Local services, mounts and secret wiring
```

### Choices for review

| Decision | Reason |
| --- | --- |
| SQLite now, replaceable readers later | An indexed transaction updates prices and checks together. DuckDB over Parquet remains attractive for broad scans but adds file coordination for small repairs. A server database adds a service to operate. |
| Python UI using NiceGUI | Its Python event handlers can receive modifier keys. A form-only UI would need a separate calendar component. Test Ctrl and Command behavior on actual browser events. [Event documentation](https://nicegui.io/documentation/generic_events) |
| Raw historical SIP prices, literal tickers | Preserve the provider’s unadjusted price and volume. Expose this basis in the catalog. Splits can introduce price jumps and renames can break continuity. The first release presents the first saved value for each interval, with no historical revision replay. |
| Shared Python package, optional Jupyter service | Other trade-o-matic tools can read prices without starting the web app. Reuse the public views and Python reader tests when storage changes. |

The milestone covers the current local dataset. Historical “as known at” reconstruction would need a separate design. A private smoke test with one closed session must pass before calling the Alpaca integration verified. If account access or storage rights are pending, report fixture results and keep that check open. Strategy execution, backtesting, broker connectivity and cloud storage are separate product decisions.
