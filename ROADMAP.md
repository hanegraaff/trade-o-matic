# trade-o-matic roadmap

## Proposed milestone · Research with Dot on AWS

**Give Dot a question and a budget. Get back a notebook you can rerun, or a clear account of why nothing qualified.** Keep tape-deck and Jupyter usable offline. Research ends at review. No broker access.

[Try the UI mockup](docs/superpowers/specs/dot-research-preview.html) · [Architecture, MCP and Dot behavior](docs/superpowers/specs/2026-12-28-dot-research-design.md)

Start with **Sprint 11**. All rows are proposals. Each builds on the previous row. Mark reviews the design before infrastructure work begins.

### 1 · Walk through the design

| Sprint | What Mark can do | Acceptance |
| --- | --- | --- |
| 11 · UI | Open Research in the Inbox with decisions and notebooks first. Inspect a discarded idea in the journal and pause a search. | Iterate on clickable mockups with Mark. Record the agreed flow, empty, blocked and error states, and final requirements. Preserve local coverage and SQL. |
| 12 · Contracts | Trace one idea from an approved charter to a private notebook and independent verdict. | Agree on the diagram, MCP requests and responses, Dot’s decision rules and limits. Check workspace eligibility, data rights and estimated idle and per-run costs. Record open risks. |

### 2 · Deploy hello world

| Sprint | What Mark can do | Acceptance |
| --- | --- | --- |
| 13 · AWS and CI/CD | Sign in to a research sandbox and see “Hello, world” with the deployed revision. | Define everything in CDK or CloudFormation. A PR tests and synthesizes without AWS access. From reviewed main, deploy via GitHub Actions, deny anonymous access, smoke test, roll back and tear down. |
| 14 · Dot connection | Ask Dot to read a greeting, launch a harmless test job and retrieve its result. | Verify OAuth, scopes, refresh and retry with Mark’s actual client. Test an explicit recurring task separately. Record which actions need confirmation. A repeat returns one job. No privileged tools appear. |

**Mark’s fallback.** Dot stays in charge. If the client needs confirmation, Mark reviews the exact proposal and confirms that launch once. Test the assisted path too. If Dot cannot connect at all, record the integration blocker. Never report assisted runs as unattended.

### 3 · Give Dot a research team

Imagine giving Dot this assignment.

> Find an intraday strategy that beats buy-and-hold after costs. Try up to 50 ideas and spend at most $20 on computing. Show me what you learned, even if nothing works.

**You approve the plan and budget. Dot directs the research.** Codex agents invent indicators, write original Python strategies and build Jupyter notebooks. AWS runs the experiments. A separate researcher challenges the most promising results.

| Sprint | What you can do |
| --- | --- |
| **15 · Choose the history** | Pick the stocks and dates Dot can study. See any gaps before you send a private copy to AWS. You can keep using tape-deck offline. |
| **16 · Give Dot a mission** | Agree on what counts as success, how many ideas to try and how much to spend. Open the journal to see every attempt, what it cost and what’s left. Pause new work at any time. |
| **17 · Run a backtest in AWS** | Start the teaching example and close your laptop. When you return, check the purchase and sale on the chart and verify the same $97.90 in simulated profit after fees. |
| **18 · Open the notebook** | See how the strategy compared with buying and holding, how much you paid in fees and where it lost money. Pick any trade to inspect the code behind it, then rerun the study yourself. |
| **19 · Let Dot lead the search** | Dot comes up with an idea, asks Codex to write it in Python and studies the results. It can refine the strategy or drop it and try another. Follow its reasoning in the journal and confirm individual launches in your Inbox when needed. |
| **20 · Get a second opinion** | A researcher who didn’t develop the strategy reruns the exact code and tests it on dates the team never saw. Open the notebook and read what held up, what failed and what’s still uncertain. |
| **21 · Get the weekly brief** | See what Dot tried, dropped and spent while you were away. Open promising notebooks from your Inbox or see why nothing qualified. You can stop all work, including experiments already running. |

<details>
<summary>How we’ll verify each sprint</summary>

| Sprint | Acceptance |
| --- | --- |
| 15 | Export synthetic history to private S3. Compare local and DuckDB reads, including decimals, publication times, a short day and a gap. A correction creates a new version. |
| 16 | The UI and MCP show the same history. Two requests cannot spend the last slot twice. Reject unapproved, paused and over-budget work. Recover interrupted reservations. |
| 17 | An isolated Fargate job reproduces the [teaching run](#sprint-9) with one purchase, one sale, $2.10 in costs and $97.90 net. Cancel and time out jobs and reconcile usage. |
| 18 | Rerun in a clean kernel. Match the notebook, HTML and CSV to the original fills and totals. Compare successive test periods and higher costs. Preserve idle and losing runs. |
| 19 | Demonstrate Dot delegating an original indicator and strategy to Codex. Run the saved Python version in isolation. Show a refinement, an abandoned idea, a rejected duplicate, a failure and a restart. Stop at the limit. Freeze a qualifying version or report no candidate. |
| 20 | Only the independent reviewer can access reserved dates. A revised strategy needs fresh data. Record the verdict and limits. Only Mark can request a separate engineering plan. |
| 21 | Run a cycle with the laptop offline. Deliver a brief even for a missed session, pending review or no candidate. Verify spending, emergency stop and recovery from the README. |

**Release check.** Label synthetic examples separately from results on real market data. Before real research, close the [provider check](#sprint-7), verify cloud storage and sharing rights, then run one approved study within budget. Say which runs needed your help and which ran unattended. A well-documented negative result counts as success.

</details>

## Completed milestone · Comparable notebook results

**See the bottom line first and trace any trade.** Sprint 10 adds a shared performance report to the Sprint 9 simulator. The notebook is the primary research artifact.

[Alpaca equity design and data contracts](docs/superpowers/specs/2026-12-17-alpaca-equity-history-design.md) · [Portfolio and current setup](README.md)

| Sprint | What you can do at the end | Depends on | Status |
| --- | --- | --- | --- |
| [1](#sprint-1) | Download once and safely extend a history | — | Merged · [PR #3 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/3) |
| [2](#sprint-2) | **Download 24/7 crypto history from Binance.US Spot** | 1 | Merged · [PR #5 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/5) |
| [3](#sprint-3) | See coverage and download chosen dates | 2 | Merged · [PR #7 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/7) |
| [4](#sprint-4) | Fill the gaps in the displayed year | 3 | Merged · [PR #8 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/8) |
| [5](#sprint-5) | Inspect the database with SQL | 4 | Merged · [PR #9 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/9) |
| [6](#sprint-6) | Open the same prices in Jupyter | 5 | Merged · [PR #10](https://github.com/hanegraaff/trade-o-matic/pull/10) |
| [7](#sprint-7) | Download Alpaca equity prices and use them in Jupyter | 6 | Merged · [PR #11 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/11) |
| [8](#sprint-8) | Define the notebook trading API, portfolio accounting and acceptance examples | 7 | Merged · [Design and reporting guidance · PR #12](https://github.com/hanegraaff/trade-o-matic/pull/12) |
| [9](#sprint-9) | Run the trading framework in Jupyter and inspect positions, trades and P&L | 8 | Merged · [PR #13 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/13) |
| [10](#sprint-10) | Compare strategy performance and inspect any trade in Jupyter | 9 | Merged · [PR #14 and acceptance evidence](https://github.com/hanegraaff/trade-o-matic/pull/14) |

Each sprint ships a usable change. Record its branch, blockers, review evidence and merged PR in the table as work progresses. Use a fixed clock, synthetic data and a recording provider stand-in. Count HTTP attempts separately from request windows, since one window can require multiple pages.

The first seven sprints describe the data tools shipped at those revisions.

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

## Sprint 7

### Download and research Alpaca U.S. equities

Use regular New York trading sessions, including holidays and early closes. Read the same history through the UI, read-only SQL and JupyterLab. Keep the SQLite schema provider-neutral and record Alpaca SIP in the catalog.

| Test | Pass condition |
| --- | --- |
| Download Nov 25–30, 2026 | Save 66 bars for the three trading sessions. Thanksgiving and the weekend are closed. The early close is complete at 14 bars. |
| Repeat and extend a saved range | A completed repeat uses zero HTTP calls. An extension fetches only missing session bars and preserves existing prices. |
| Open SQL and Jupyter without provider access | Both read the same saved prices, with session dates, UTC timestamps and exact prices. The catalog identifies Alpaca SIP. |
| Start with older databases in the data directory | Create the canonical equity database and preserve the existing files. |

**Release check.** With authorized access and private retention, compare one saved historical session with the Alpaca SIP response and repeat for zero additional calls. Provider verification is pending.

[Implementation plan and acceptance evidence](docs/superpowers/plans/2026-12-17-alpaca-equity-history.md)

## Sprint 8

### Design the notebook trading framework

The [specification and notebook example](docs/superpowers/specs/2026-12-20-notebook-trading-design.md) define the trading vocabulary, when prices become available, how orders become fills and how those fills change cash, positions and P&L. The design includes worked examples and acceptance criteria for Sprint 9.

## Sprint 9

### Implement and run the trading framework in Jupyter

Follow the [Jupyter setup](README.md#run-a-historical-simulation-in-jupyterlab) to step through the [synthetic notebook](apps/jupyter/simulation.ipynb). The [implementation plan](docs/superpowers/plans/2026-12-25-notebook-simulation.md) maps the Sprint 8 design to the reader, simulator and offline Docker checks.

Use a saved price history, express the rule in Python, call `buy()` and `sell()`, then inspect `show_positions()`, `show_pnl()` and `show_trades()`. Keep each simulated portfolio separate. No broker connection.

| Test | Pass condition |
| --- | --- |
| Step through the teaching notebook | Only published bars are visible. A 10:15 decision fills at 10:30. Mark both fills on the price chart. |
| Buy 10 at $100 and sell at $110 with a 0.10% charge each way | $10,000 becomes $10,097.90. No shares remain. One trade reconciles with two fills. |
| Sell part of a position built from multiple purchases | Match the oldest shares first. Reconcile remaining shares, fees, realized P&L and unrealized P&L with the design’s worked example. |
| Build from a clean checkout and replay twice | The Jupyter build inputs are present. Both offline runs agree on trades and net P&L. Rejected orders leave cash and shares untouched. |

## Sprint 10

### Standardize performance reporting in the notebook

[Design](docs/superpowers/specs/2026-12-26-notebook-reports-design.md) · [Plan](docs/superpowers/plans/2026-12-26-notebook-reports.md) · [Notebook instructions](README.md#report-a-strategy-in-a-notebook)

| Test | Pass condition |
| --- | --- |
| Run the teaching example | First output shows +$97.90 and +0.98%, with $100 gross and $2.10 costs. Entry, size and exit are explicit. |
| Select any matched trade | Show the right instrument and session with separate decisions, fills and shares held on the same clock. Count every fill once. |
| Inspect an idle or losing run | Preserve zero and negative results. Reconcile totals with the simulator and keep the notebook usable offline. |

---

[AI-only implementation checklist](docs/superpowers/plans/2026-12-12-tape-deck.md)
