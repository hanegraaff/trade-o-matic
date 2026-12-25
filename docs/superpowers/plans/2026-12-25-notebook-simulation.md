# Sprint 9 notebook simulation implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal** — Run a Python rule on saved equity prices and follow every simulated trade offline.

**Architecture** — Read all symbols in one SQLite transaction. Give each replay its own clock and FIFO account. Derive detached DataFrames and notebook SVGs from immutable observations and executions.

**Tech stack** — Python 3.11+, Decimal, pandas, exchange_calendars, JupyterLab, Docker Compose.

**Spec** — [Sprint 8 design and frozen acceptance cases](../specs/2026-12-20-notebook-trading-design.md) at `1bdaeb7`.

## Global Constraints

Raw Alpaca SIP 15-minute regular sessions, USD, long-only whole shares, next-open fills, FIFO, session-end liquidation. No network, orders outside simulation, provider credentials or changes to saved history. Synthetic fixtures only. Run `python3 -m unittest discover -s tests -v` after each task. Expect success with container tests enabled in the last task.

## Review Focus

- Concurrent replacement of the database must invalidate the snapshot.
- Saved steps cannot see later candles or the rest of a filled candle.
- New marks must survive the delayed release of older observations.
- Partial exit and forced exit at one open must preserve every fee and marker.
- Rerunning the example must leave a private notebook and the source database unchanged.

### Task 1: Freeze the price history

**Files** — `src/trade_o_matic/market_data/readers.py`, `src/trade_o_matic/simulation/{__init__,prices}.py`, `tests/test_simulation_prices.py`.

**Interfaces** — Consume the existing bar reader and exchange sessions. Export `read_prices(symbols, *, start, end) -> Prices` with immutable metadata and private session bars.

- [x] Test a synthetic store for a complete day (26), holiday (0), short day (14), digest change on correction, replacement, bad feed, times, volume, OHLC and missing bars.
- [x] Run `python3 -m unittest discover -s tests -p test_simulation_prices.py -v` and observe missing API.
- [x] Reuse the reader query on a shared read-only connection. Check database identity and data version before and after. Validate against every scheduled slot and hash input rows, schedule and conventions.
- [x] Repeat the focused command and full suite successfully. Commit the snapshot reader and tests.

### Task 2: Replay and reconcile

**Files** — `src/trade_o_matic/simulation/{__init__,engine,account,views}.py`, `tests/test_simulation.py`.

**Interfaces** — Consume Prices. Export `Simulation(prices, *, cash, cost_bps)`, replay steps, bound order methods, close, account accessors and all tabular show methods per spec.

- [ ] Test visibility (1 then 2 bars), paused steps, 10:30 and 11:15 fills, stale and tied marks, flat and idle days, DST, early exits, cancellations, cash competition, invalid calls and isolated runs. Check $10,097.90, $88.89 realized and $49.45 unrealized, zero tiny proceeds, partial liquidation and exact allocation.
- [ ] Run `python3 -m unittest discover -s tests -p test_simulation.py -v` and observe missing Simulation.
- [ ] Implement single-use replay, ordered pending requests, immutable records and half-even fee allocation. Capture one equity point per step and derive detached tables with stable schemas and completion labels.
- [ ] Repeat the focused command and full suite successfully. Commit replay, account, tables and tests.

### Task 3: Display and run the notebook

**Files** — `src/trade_o_matic/simulation/{charts,views}.py`, `apps/jupyter/{Dockerfile,getting_started.ipynb,simulation.ipynb,example.py}`, `compose.yaml`, `.dockerignore`, `README.md`, `ROADMAP.md`, `tests/test_simulation.py`, `tests/test_research_container.py`.

**Interfaces** — Consume Simulation and its records. Return notebook SVGs from `show_prices(symbol, *, day)` and `show_equity()`. Keep the existing saved-history notebook.

- [ ] Test published-only candles, overlapping markers, rejections, flat equity and two offline executions of the teaching cells with matching fills, trades and $97.90 net.
- [ ] Run focused simulation and Docker tests and observe missing charts and image inputs.
- [ ] Draw charts from visible records. Restore the research profile with read-only data and private notebooks. Ship a synthetic SQLite example isolated from saved history and document all six steps.
- [ ] Run `TAPE_DECK_TEST_DOCKER=1 python3 -m unittest discover -s tests -v` from a clean build. Check private persistence, authentication, no credentials, no writes and identical results except run IDs. Commit integration and documentation.

## Review and delivery

Give the independent reviewer the frozen design, candidate SHA, diff, commands and clean synthetic reproduction. Record both verdicts, checks and limitations in the open PR for Mark's squash review.
