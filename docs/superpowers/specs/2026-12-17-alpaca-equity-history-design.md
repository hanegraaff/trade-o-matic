# Alpaca equity history for tape-deck

[Roadmap](../../../ROADMAP.md)

Mark chose Alpaca U.S. equity prices for local downloads and Jupyter experiments. Retain the current calendar, gap repair, SQL workspace and notebook readers. Retrofit the existing tape-deck flow so its definition of coverage follows U.S. equity sessions. Reusing Sprint 1 wholesale would discard the newer workflows, and a multi-provider picker is unnecessary for the requested switch.

## Market data and calendar

- Fetch raw 15-minute USD stock and ETF bars from the Alpaca historical stock bars endpoint. Request consolidated SIP explicitly with ticker mapping disabled. Accept either the Alpaca API key pair supplied by the local ignored `.env` file or a pre-issued data-scoped OAuth token. A complete key pair takes precedence and a partial pair produces setup feedback before making a request. Credentials belong to the tape-deck data downloader. With neither credential configured, local browsing works and downloads produce setup feedback.
- Use an offline XNYS calendar and inclusive New York session dates. Normal sessions have 26 bars and 1 p.m. closes have 14. Show holidays and weekends as Market closed. Closed dates are inert and never contribute gaps. Use New York time for the session and evaluation display. A bar is due after it closes plus 15 minutes.
- Batch adjacent missing slots in trading-session order, including across scheduled closures. Stop a window at a due slot outside the target set. Follow Alpaca page tokens and save only requested session bars. Preserve existing bars, resume after interruption and keep ordinary repeats local. Pace retries using the existing rolling cap and Alpaca's rate-limit headers.

[Alpaca historical bars](https://docs.alpaca.markets/us/reference/stockbars) · [SIP eligibility](https://docs.alpaca.markets/us/docs/market-data-faq) · [NYSE calendar](https://www.nyse.com/trade/hours-calendars)

## Canonical SQLite contract

Use the separate private file `equity-history.sqlite3` with a new application ID and schema version. Reject an incompatible file before SQLite can change it. Leave preexisting Sprint 1 and Binance databases alone. The app's provider is Alpaca SIP. The relation and column names are provider-neutral.

| Relation | Data |
| --- | --- |
| `bars` | One row per ticker and UTC interval start. Include `session_date`, `time_utc`, exact decimal OHLC text, integer share volume and the UTC fetch time. |
| `coverage` | One row per due slot with its ticker, UTC interval start, session date, status and check time. |
| `daily_coverage` | One row per session with due slots. Include stored and due counts, full-session bar count, status and evaluation time. |
| `catalog` | One row per ticker with prices. Include provider, market, feed, adjustment, interval, tracked dates and aggregated coverage. |

Keep the Python reader names and inclusive date format. Filters use `session_date`, rows keep UTC timestamps, and SQL, Python and the UI use the same saved data. SQL presets bind `:symbol` and continue the existing read-only limits. Jupyter opens the shared database read-only and works after tape-deck stops.

## Acceptance

- Across Nov 25–30, 2026 expect 26, 0, 14, 0, 0 and 26 eligible bars by date after the delay. A closed-only range makes zero provider calls. Check the UTC shift across daylight saving time.
- At 10 a.m. ET on a regular day, only the 9:30 a.m. bar is due. A fully saved early close is complete, and closed dates cannot enter a selection or gap repair.
- An overlapping download fetches just the uncovered bars and a completed repeat makes zero requests. A failed later page preserves earlier prices and leaves the unfinished intervals retryable. A rejected credential provides actionable feedback.
- SQL and Jupyter return the same ordered synthetic prices with provider-neutral names and the catalog reports Alpaca SIP. Preserve both legacy database formats and keep the credential out of Jupyter. Live provider verification requires authorized access and private retention.
