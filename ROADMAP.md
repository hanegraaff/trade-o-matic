# trade-o-matic roadmap

## Next milestone · tape-deck

**Choose a ticker and dates. Let tape-deck plan the work.** Its job is to make historical prices available locally while spending as few Alpaca requests as possible. It checks the market calendar and the database, batches missing intervals, respects the request budget and resumes where it left off.

[Design and mockups](docs/superpowers/specs/2026-12-12-tape-deck-design.md) · [Portfolio overview](README.md)

| Sprint | What you can do at the end | Depends on | Status |
| --- | --- | --- | --- |
| [1](#sprint-1) | Download once and safely extend a history | Approved | In review on `codex/tape-deck-sprint-1` · [PR #3 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/3) |
| [2](#sprint-2) | See which trading days are usable | 1 | Proposed |
| [3](#sprint-3) | Fill one gap, a selection or a whole year | 2 | Proposed |
| [4](#sprint-4) | Inspect the database with SQL | 3 | Proposed |
| [5](#sprint-5) | Open the same prices in Jupyter | 4 | Proposed |

These are acceptance tests for the proposed build. Each sprint ships a usable change. Record its branch, blockers, review evidence and merged PR in the table as work progresses. Use a fixed clock and synthetic data with a recording Alpaca stand-in. Count HTTP attempts separately from request windows, since one window can require multiple pages.

## Sprint 1

### Download once and grow the history

Start the local Docker app. Enter a U.S. stock or ETF and an inclusive date range. Save regular-session 15-minute prices in SQLite. The Python app takes care of the exchange schedule, existing data, pagination, rate limits and recovery. Stored prices stay unchanged.

```mermaid
flowchart LR
  A[Requested dates] --> B{Any new intervals?}
  B -->|No| C[Local result]
  B -->|Yes| D[Batch missing intervals]
  D --> E[Fetch and save each page]
  E --> C
```

| Test | Pass condition |
| --- | --- |
| Start with an empty database | Only ticker, start, end and Download are interactive. A weekend-only range makes zero requests. |
| Download NVDA for Oct 5–7, 2026, then Oct 6–9 | The first request saves 78 bars. The second requests only Oct 8–9 in one window. The database holds 130 unique bars after recreating the container. |
| Repeat that range or submit it twice concurrently | A completed range costs zero calls. Concurrent identical submissions share one fetch. Original prices and fetch times stay identical. |
| Send a short page with a continuation token, then interrupt page two | The first page persists. Unfinished intervals remain unchecked. Resubmission requests only outstanding intervals. |
| Simulate a rate limit and an expired credential | Honor the provider’s wait time, cap attempts at 180 per rolling minute or a lower limit, and stop on an authentication error. No credentials appear in logs. |

## Sprint 2

### See which days are usable

Choose a saved ticker or add another one. See up to a year at a time. Each day shows coverage derived from the saved prices. A muted dash marks a market closure. Click a day for its 15-minute detail.

```mermaid
flowchart LR
  A[Exchange schedule] --> C[Compare each interval]
  B[Local prices] --> C
  C --> D[Day map and gap list]
  C --> E[Coverage by ticker]
```

| Test | Pass condition |
| --- | --- |
| Load the [sample year](docs/images/tape-deck/catalog.png) from Dec 2025 through Nov 2026 | NVDA shows 6,420 of 6,502 bars across 251 sessions. The map shows 246 complete, two partial and three missing days. The list has three rows. |
| Inspect Nov 18, Nov 19, Thanksgiving and Nov 27 | Nov 18 has three unchecked slots. Nov 19 has one checked slot without a bar. Thanksgiving is inert. Nov 27 expects 14 bars. |
| Add AAPL, switch back, then extend NVDA across an unrequested week | AAPL has independent counts. The intervening trading days appear as unchecked gaps. Switching tickers and paging through years make zero Alpaca calls. |
| Evaluate a normal session at 10 a.m. Eastern with one saved bar | Show one of one due, 26 for the full day, and the evaluation time. The day is still in progress. |

## Sprint 3

### Repair exactly the gaps you choose

Click a day or a gap row. Ctrl-click or ⌘-click to toggle dates. **Fill gaps** checks missing intervals on that selection. **Fill all gaps** handles the visible year for the current ticker. Both use the same planner as the first download.

```mermaid
flowchart LR
  A[One day] --> P[Plan missing intervals]
  B[Selected days] --> P
  C[All visible gaps] --> P
  P --> D[Save new bars]
  D --> E[Recalculate coverage]
```

| Test | Pass condition |
| --- | --- |
| Click Oct 5, then add Oct 6 and Oct 7 | The date becomes “3 days selected”. Three slightly larger dark green cells form one band without checkmarks. Selecting sends zero requests. |
| Toggle Oct 6 off, then fill | Two windows add 52 bars. Oct 6 stays missing. Selecting only complete days disables Fill gaps. |
| From the original sample, choose the Oct 5–7 gap row and add Nov 18 | Four selected days include 23 saved bars. Two windows add 81 bars. All 23 original rows stay identical. |
| From the original sample, fill all gaps | Three windows target 82 slots. The fixture returns 81 prices. One gap remains at Nov 19, 13:00 Eastern. A regular repeat makes zero calls. Explicitly filling that gap retries one slot. Other tickers and years stay unchanged. |

## Sprint 4

### Explore local prices with SQL

Run a preset or write a read-only query against the same database. Compare the result with the calendar.

```mermaid
flowchart LR
  A[Preset or custom SQL] --> B[Read-only connection]
  B --> C[Local prices and coverage]
  C --> D[Up to 100 rows]
```

| Test | Pass condition |
| --- | --- |
| Run Gap days on the original sample, then after filling all gaps | SQL returns five dates, then one. The calendar and the catalog agree with each result. |
| Query 101 rows, attempt a write, attach a file and run a deliberately expensive query | Show 100 rows and flag truncation. Reject writes and attachments. Interrupt at the two-second budget. The database stays intact. |
| Disconnect Alpaca and run all four presets | Latest prices, gap days, missing intervals and bars per day still work. Zero network calls to Alpaca. |

## Sprint 5

### Use the same history in Jupyter

Start the optional JupyterLab service. Read saved prices and coverage with Python or SQL. Work offline. A range wider than the saved history returns the rows available.

```mermaid
flowchart LR
  A[tape-deck] -->|Write| B[(SQLite)]
  B -->|Read| C[SQL workspace]
  B -->|Read only| D[JupyterLab]
```

| Test | Pass condition |
| --- | --- |
| Save Oct 5–7 and ask Python for Oct 1–9 | The notebook receives exactly the same 78 ordered rows as SQL. A disjoint request returns an empty frame with the same columns. No fetch occurs. |
| Add Oct 8, read again, then stop the app | The next read shows 104 bars. Prices and time-stamped coverage remain readable offline. Database writes fail and the notebook has no provider secret. |
| Start from a clean checkout using the README, then recreate both containers | The local UI and authenticated notebook start. Prices and a private test notebook survive. The public README shows the running app using synthetic data. |

**Release check.** With authorized private Alpaca access, download one past full session, compare saved regular-session bars with the response and repeat for zero additional calls. Keep prices and credentials private. Until this check passes, describe provider verification as pending.

---

[AI-only implementation checklist](docs/superpowers/plans/2026-12-12-tape-deck.md)
