# trade-o-matic roadmap

## Next milestone · tape-deck

**Download and inspect local Binance.US Spot history.** Choose a pair and inclusive UTC dates. tape-deck checks local coverage, batches the missing 15-minute candles and resumes interrupted downloads. A repeat of a completed range stays local.

[Design and data contracts](docs/superpowers/specs/2026-12-12-tape-deck-design.md) · [Portfolio and current setup](README.md)

| Sprint | What you can do at the end | Depends on | Status |
| --- | --- | --- | --- |
| [1](#sprint-1) | Download once and safely extend a history | — | Merged · [PR #3 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/3) |
| [2](#sprint-2) | **Download 24/7 crypto history from Binance.US Spot** | 1 | Merged · [PR #5 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/5) |
| [3](#sprint-3) | See coverage and download chosen dates | 2 | Merged · [PR #7 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/7) |
| [4](#sprint-4) | Fill the gaps in the displayed year | 3 | Merged · [PR #8 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/8) |
| [5](#sprint-5) | Inspect the database with SQL | 4 | Merged · [PR #9 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/9) |
| [6](#sprint-6) | Open the same prices in Jupyter | 5 | Implemented · [`codex/tape-deck-sprint-6`](https://github.com/hanegraaff/trade-o-matic/tree/codex/tape-deck-sprint-6) |

Each sprint ships a usable change. Record its branch, blockers, review evidence and merged PR in the table as work progresses. Use a fixed clock, synthetic data and a recording Binance.US stand-in. Count HTTP attempts separately from request windows, since one window can require multiple pages.

## Sprint 1

The local Docker app, planner, single writer and private SQLite store shipped in [`74b36c3`](https://github.com/hanegraaff/trade-o-matic/commit/74b36c390464632d49b290e1625630f00f11582c). The [original acceptance tests](https://github.com/hanegraaff/trade-o-matic/blob/74b36c390464632d49b290e1625630f00f11582c/ROADMAP.md#sprint-1) record what shipped. Binance.US support starts in Sprint 2.

## Sprint 2

### Switch the project to crypto and Binance.US Spot

Deliver the Binance.US Spot download workflow before building the coverage screen. Keep the same local download workflow, storage protections, request budget, review process and research boundaries. This sprint covers historical market data only.

- **Code and tests** — Use trading pairs, UTC days and fractional volumes throughout the UI, planner, downloader, database, fixtures and browser tests.
- **Configuration** — Replace the provider module in the Docker build, remove obsolete dependencies and secret mounts, and verify Compose and CI with no exchange credentials.
- **Documentation** — Update setup instructions, examples, designs, plans, diagrams and all four previews. Check research templates and replace market-specific examples in the research skill. Audit every tracked filename, text file and image for leftover assumptions. Preserve project guidance and Git history.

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
| Start from a clean checkout and download Oct 10–11, 2026 | Only pair, start, end and Download are interactive. The weekend yields 192 candles. A future-only range makes zero calls. |
| Download BTCUSD for Oct 5–7, 2026, then Oct 6–9 | Save 288 bars, then request only Oct 8–9 in one window. All 480 unique bars and fractional volumes survive container recreation. |
| Repeat the range or submit it twice concurrently | A completed range costs zero calls. Identical concurrent submissions share one fetch. Original prices and fetch times stay identical. |
| Interrupt the second page of an 11-day download | Keep the first 1,000 bars. The remaining 56 are unchecked. Resubmission requests only those 56. |
| Simulate throttling, an access denial and an unknown pair | Respect the exchange wait time and the local cap of 180 attempts per rolling minute or a lower configured limit. Stop on denied access or invalid input. Never switch venues. |
| Start with a Sprint 1 database present | Its contents stay untouched. Only Binance.US Spot rows count toward crypto coverage. |
| Review the entire tracked project | No references to the previous provider, instruments, market sessions or token setup remain in code, configuration, tests, documentation or visuals. Automated tests make zero real exchange calls. |

## Sprint 3

### See which days are usable

Choose a saved pair or add another one. See up to a year at a time. Toggle UTC days to download them, or click a gap row to load an editable range. The earliest ten dates with gaps are available as shortcuts.

```mermaid
flowchart LR
  A[Closed UTC intervals] --> C[Compare each interval]
  B[Local prices] --> C
  C --> D[Day map and gap list]
  C --> E[Coverage by pair]
```

| Test | Pass condition |
| --- | --- |
| Load the synthetic year from Dec 2025 through Nov 2026 | BTCUSD shows 34,748 of 35,040 bars across 365 days. The map shows 360 complete, two partial and three missing days. The list has three rows. |
| Inspect Oct 5–7 and Nov 18–19, 2026 | The missing-date shortcuts show Oct 5, 6, 7, Nov 18 and Nov 19 in order, each with its missing candle count. Every full day expects 96 slots. |
| Add ETHUSD, switch back, then extend BTCUSD across an unrequested week | ETHUSD has independent counts. All seven intervening days appear as unchecked gaps. Switching pairs and paging through years make zero provider calls. |
| Evaluate today at 10:00 UTC with all closed bars saved | Show 40 of 40 due, 96 for the full day on focus, and the evaluation time. The day is still in progress. |
| Select Oct 5–7, then deselect Oct 6 | Date inputs are disabled while any date is selected. **Download 2 days** makes two requests for Oct 5 and 7, leaves Oct 6 missing and restores the editable draft. Unchecking the last date also restores it. |
| Click a grouped gap or a partial-day row | The row fills both editable date inputs without sending a request. A download of the Nov 19 gap explicitly retries the one checked absence. |
| Download Oct 1 and Oct 15 as separate ranges | The missing-date list shows Oct 2–11 with `...` to indicate more results. Selecting a shortcut only changes the selection. |

## Sprint 4

### Repair the displayed year

**Fill all gaps** checks every missing interval in the visible year for the current pair using the same planner as the range and selected-date downloads.

```mermaid
flowchart LR
  A[All visible gaps] --> P[Plan missing intervals]
  P --> D[Save new bars]
  D --> E[Recalculate coverage]
```

| Test | Pass condition |
| --- | --- |
| From the original sample, fill all gaps | Three windows target 292 slots. The fixture returns 291 prices. One gap remains at Nov 19, 13:00 UTC. A regular repeat makes zero calls. Explicitly filling that gap retries one slot. Other pairs and years stay unchanged. |

## Sprint 5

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
| Disconnect Binance.US and run all four presets | Latest prices, gap days, missing intervals and bars per day still work. Zero network calls to Binance.US. |

## Sprint 6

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
| Save Oct 5–7 and ask Python for Oct 1–9 | The notebook receives exactly the same 288 ordered rows as SQL. A disjoint request returns an empty frame with the same columns. No fetch occurs. |
| Add Oct 8, read again, then stop the app | The next read shows 384 bars. Prices and time-stamped coverage remain readable offline. Database writes fail and the notebook has no provider secret. |
| Start from a clean checkout using the README, then recreate both containers | The local UI and authenticated notebook start. Prices and a private test notebook survive. The public README shows the running app using synthetic data. |

**Release check.** With authorization for access and private retention, download one past UTC day from Binance.US Spot, compare the saved candles with the response and repeat for zero additional calls. Keep prices and credentials private. Until this check passes, describe provider verification as pending.

---

[AI-only implementation checklist](docs/superpowers/plans/2026-12-12-tape-deck.md)
