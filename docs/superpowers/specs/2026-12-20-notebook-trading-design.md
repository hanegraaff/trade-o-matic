# Sprint 8 · Read a trading notebook like a set of instructions

**Sprint 8 design · December 20, 2026.** The examples describe the historical simulation API to be built in [Sprint 9](../../../ROADMAP.md#sprint-9). No trading API ships with this document.

## What Mark should be able to read

A notebook should make the decision, the purchase, the sale and the result easy to find. The framework keeps time, checks available cash, records fills and calculates profit. A reader should be able to explain any trade by stepping through the same cells that produced the report.

Here is the proposed teaching example. XYZ and its prices are synthetic. The example is intentionally too simple to be investment research. The six steps to follow are **read prices → evaluate the rule → buy → sell → show P&L → show trades**. Keep both orders in a single chronological loop. Each block is a separate notebook cell.

```python
from datetime import time
from IPython.display import display
from trade_o_matic.simulation import Simulation, read_prices

prices = read_prices(["XYZ"], start="2026-10-05", end="2026-10-06")
```

```python
def rising(morning):
    """Return whether the second completed bar closed above the first."""
    return morning[-1].close > morning[-2].close
```

```python
sim = Simulation(prices, cash="10000.00", cost_bps=10)
buy, sell = sim.buy, sim.sell

for step in sim.replay():
    if step.time == time(10, 15) and rising(step.bars("XYZ", count=2)):
        buy("XYZ", shares=10, reason="Second close rose")
    if step.time == time(10, 30):
        display(sim.show_positions())
    if step.time == time(11, 0) and sim.position("XYZ").shares:
        sell("XYZ", reason="Timed exit")
```

```python
display(sim.show_positions())
display(sim.show_pnl())
display(sim.show_trades())
display(sim.show_prices("XYZ", day="2026-10-05"))
```

The trading cell constructs a new simulation every time. The aliases are ordinary bound methods. A reader can use `sim.buy(...)` directly. To use bare display names, bind `show_pnl, show_trades = sim.show_pnl, sim.show_trades` in the same setup cell. At 10:30 the reader can see what actually filled before the rule considers a sale.

## Approaches

| Approach | What the notebook gains | What it costs |
| --- | --- | --- |
| Global helpers with a current account | Fewest characters | Executing cells out of order can change a different account silently. |
| One simulation per run, with bound verbs | Short calls, explicit ownership and two independent portfolios in one kernel | One setup cell. **Recommended.** |
| A strategy class with event handlers | Useful for many asynchronous order states | The reader must follow callbacks to understand a single trade. Defer until a real use case needs them. |

The proposed defaults below are design choices for review. Keep the callable vocabulary small. Let ordinary Python express indicators, ranking and branching. No new parser, broker client, credential handling, paid data or order route.

## One clock, two kinds of information

Reuse [the tape-deck readers](../../../src/trade_o_matic/market_data/readers.py) and [exchange schedule](../../../src/trade_o_matic/market_data/schedule.py). Keep the historical SQLite store read-only. Place the proposed public entry points in `trade_o_matic.simulation`, apart from ingestion.

1. `read_prices(symbols, *, start, end)` reads a fixed set of unique symbols over inclusive New York dates. Return an immutable, replayable snapshot handle with identity, dates, symbols, feed, adjustment and coverage. No network calls. Use the existing database path and read each symbol through the existing readers. Require a stable snapshot across reads, verify its identity before and after, and fail on changes. Record a content digest of the selected rows, calendar and data conventions. A historical file may contain later corrections.
2. Validate every expected regular-session slot, including short days. Reject incomplete coverage, wrong feed or interval, duplicate or unordered timestamps, inconsistent session dates, invalid prices or malformed volume with symbol, time and reason before opening a run. Accept a holiday in a range. An empty calendar produces an empty replay. Start with raw Alpaca SIP, 15-minute bars, U.S. stocks, whole shares and USD. No overnight positions in this version.
3. `Simulation(prices, *, cash, cost_bps)` creates one cash account. Require positive finite decimal cash and a finite nonnegative cost rate below 10,000 basis points. Accept decimal strings, integers and Decimal values. Reject floats and booleans. Keep run identity, price identity, settings and model version with results.
4. `replay()` yields a single step across **all** symbols for each scheduled open, in ascending UTC order. Each step first applies previously queued requests at this open, then releases bars whose availability time has arrived, then yields control to the notebook. `step.at` is aware UTC, `step.day` is a New York date and `step.time` is its local wall time. Only the fill record may reveal that open for a filled order. No public future row indexing.
5. The first release of a bar is 15 minutes after its end. At 10:15 the latest visible bar spans 09:45–10:00. `step.bars(symbol, count=n)` returns up to n published bars for that session oldest first, as an immutable tuple. Empty before publication. Convert the reader’s price strings directly to Decimal open, high, low and close values, with integer volume. Test that a move from "99" to "100" is an increase. Expose only this history to the teaching rule. Reject invalid counts and unknown symbols. The clock prevents accidental look-ahead through this API. A Python notebook can still read outside data.
6. A valid `buy` or `sell` returns a request ID. Nothing fills in the calling step. The next scheduled open **strictly after** the call is the first eligible fill. The example buys at 10:30 and sells at 11:15. Use actual session boundaries, including early closes. At the last scheduled open, apply queued requests, liquidate any remainder at that open with the usual costs and a recorded session-end reason, then yield a read-only step. Reject buys whose first fill would be at or after that last open. A previously requested sale may fill at the last open. No request rolls into another day.
7. Finish by exhausting the iterator. Replaying a used simulation or trading outside an active decision step raises a clear state error. Recreating the simulation resets everything. A paused iterator (including a loop stopped by `break`) stays at its current step, accepts valid requests for that step and can resume through that same iterator. Never guess when a Python loop has ended. Explicit `sim.close()` on an unfinished simulation abandons pending requests, records cancellation, disables trading and leaves a partial result. Label nonfinal displays as incomplete. Only exhaustion permits a final report. Reading results must never resume the clock or place an order.

## Orders, positions and money

- `buy(symbol, *, shares, reason="")` requests a positive whole number. `sell(symbol, *, shares=None, reason="")` defaults to the entire holding at submission. Explicit quantities support reducing a position. Additional buys add to a holding. Closing and buying again starts a new position. Cash, holdings and recorded rows have no public setters.
- Reject invalid calls immediately with a typed error and no account mutation. This includes unknown symbols, nonpositive or fractional quantities, an empty sale, an oversell, an unavailable next open and a second pending request on the same symbol. Expose pending requests read-only. Queue valid requests in submission order across symbols.
- At the next open process in that order, including same-time competition for cash. A purchase must fit the then available cash including costs. Otherwise record a rejected request with the reason, no fill and no change to balances. A sale releases net proceeds immediately in this simulation. No implicit resizing, partial execution, borrowing, shorts or settlement model. Assume the open is fully available. This is an explicit simulation assumption. Per-side costs model trading friction without changing the recorded price.
- Use exact decimal prices and integer quantities. Compute each side’s cost as `price × shares × cost_bps / 10000`, rounded once to cents with round-half-even. Cap the rounded sale charge at exact sale proceeds if rounding would otherwise make proceeds negative. Preserve sub-cent trade value and cash precision. Match sales to purchases oldest first per symbol (FIFO). For each partial match allocate the remaining entry cost in proportion to remaining shares, rounding half-even to cents and capping at the unallocated charge. Give the last slice the remainder. Split an exit cost across matched lots by the same method in FIFO order. Round only for these allocations, charges and display. A fill can close several lots.
- `cash = initial cash − purchase values − purchase costs + sale values − sale costs`. Realized net P&L sums closed matches. Unrealized net P&L sums open shares times (mark minus entry) less their remaining entry costs. No hypothetical sale fee. Mark at the newest observation known for that symbol, comparing fill time with **bar end**, and prefer the fill at a tie. An older bar published later cannot override a newer fill. Equity equals cash plus marked positions. At every step, `equity − initial cash = realized net + unrealized net`. Do not subtract fees twice.

## Data model

Keep immutable facts in memory for the first release. Derive positions, trades and summaries from those facts. Store times in UTC, expose New York labels and include stable IDs in tables and exports. Each run owns its own monotonic sequence to order ties. Do not add trading tables to tape-deck.

| Record | Key and minimum fields | Use |
| --- | --- | --- |
| Price snapshot and bar | Snapshot identity, symbol, UTC start, end, available time, session, open, high, low, close, volume | Reproduce exactly what a decision could observe. |
| Run | Run ID, snapshot identity, initial cash, currency, model version, settings, start and completion state | Separate accounts and label partial output. |
| Order request and result | Run and request ID, sequence, decision time, symbol, side, shares, reason, eligible time, outcome, rejection reason | Append a result for each queued request. System exits are separately identified. |
| Fill | Run and fill ID, request ID, execution time, side, symbol, shares, raw price, cost, signed cash change | Exactly one fill per successful request in this version. Keep a separate fill key for future partial fills. |
| Open lot and position | Entry fill ID, remaining shares and entry cost. Group by run and symbol for quantity, weighted entry price excluding costs, mark, mark time and unrealized net | Produce a read-only snapshot at a given step. |
| Trade | Run, entry fill ID, exit fill ID, matched shares, times, prices, allocated costs, gross and net P&L | One row per matched pair. Never count an open lot as a closed trade. |
| Equity point | Run, step time, cash, market value, cumulative costs, realized, unrealized, equity and drawdown | Plot one point per step and carry flat days. Include initial equity in the running peak. |

```mermaid
flowchart LR
    Data[Saved bars] --> Clock[Published bars at this step]
    Clock --> Rule[Notebook rule]
    Rule --> Request[Buy or sell request]
    Request --> Execution[Simulated next open]
    Execution --> Fill[Fill or rejection]
    Fill --> Account[Cash and open lots]
    Account --> Views[Positions, P&L and matched trades]
```

## Reading the portfolio

`sim.cash` and `sim.position(symbol)` return current read-only values. A known flat symbol returns zero shares and no average price. Use buy and sell to change the portfolio. The following views work in a notebook without hidden state. Each returns a detached table or a chart for display. Mutating a returned table cannot change the run.

| Call | Result |
| --- | --- |
| `show_positions()` | Table of open positions, market value, basis, remaining costs and unrealized P&L. Stable columns when flat. |
| `show_pnl()` | One portfolio row with initial cash, current cash, market value, realized and unrealized net, charged costs, equity, net return and maximum drawdown. |
| `show_pnl(by="day")` | One row per observed session including idle days. Daily net equals ending equity less prior ending equity, starting from initial cash. Include cumulative equity and running drawdown. |
| `show_trades(symbol=None)` | Closed matches ordered by exit sequence then entry sequence, linked to both reasons. Include costs and net dollars. |
| `show_orders()` and `show_fills()` | Chronological request outcomes and actual simulated executions. Empty tables keep their schema. |
| `show_prices(symbol, *, day)` | One session of candles with labeled buy and sell markers at exact fill prices and times. Show all fills once, including an open leg. During replay draw only published candles, even if a fill is already visible on a more recent time slot. A fill cannot release the rest of its candle. |
| `show_equity()` | Account value and decline from its running high. Support flat curves. |

Use the same records for HTML, CSV and charts. Label the count of matched trades separately from fills. A future simulator could supply different execution or cost rules while keeping these facts and views. Broker paper, live orders, external event infrastructure, persistent ledgers, overnight adjustments and portfolio optimization each need their own scope and authorization.

## What must pass before delivery

Use synthetic fixtures, deterministic clocks and the ordinary test entry point. An independent reviewer should verify the arithmetic from fills and the public notebook before implementation is accepted.

| Case | Observable result |
| --- | --- |
| Read and decide | At 10:00 only the first bar is visible. At 10:15 two bars are visible. Changing later prices cannot alter the earlier decision. No same-step fill. |
| Buy, mark, sell | From $10,000 at 10 bp, buy 10 at $100. Cash $8,999, fee $1, equity $9,999. At a known $105 mark, unrealized net $49. Sell all at $110 for a $1.10 cost. Gross $100, net $97.90, cash and equity $10,097.90. Two markers and one matched trade. |
| Multiple lots | Buy 4 at $100 and 6 at $110, sell 5 at $120, all at 10 bp. Match 4 then 1. Realized net $88.89, five shares left at $110 with $0.55 entry cost. At $120 the unrealized net is $49.45. Reconcile cash and equity. |
| Concurrency and failure | Two buys each needing $600 against $1,000 at zero costs fill only the first. A rejected order has no marker. Oversells, duplicate requests, missing slots and replay after completion fail as specified. |
| Tiny proceeds | With $2 and 9,999 bp, buying one share at $1 uses the full balance. A forced sale at $1.006 caps the rounded fee at $1.006 and leaves zero cash. |
| Calendar and lifecycle | Check DST, an early close with a 12:45 final open, holidays, no trades, a forced exit, interrupted iteration and two simulations sharing prices. Verify an idle day contributes zero and the example run is independent of cell reruns. |
| Readable delivery | Start with a clean checkout and a synthetic database. Run the notebook twice in fresh, offline Docker kernels. Match fills and results exactly except run IDs. Verify markers against the fill table, the six reading steps and no writes or secrets. |

**Sprint 9 integration dependency.** The current [Compose profile](../../../compose.yaml) refers to two files removed in commit `8c4972e`. A cached image can still run. Provide a buildable Jupyter image and clean synthetic example under `apps/jupyter/`. Update Compose, Docker build allowlist, README and [container test](../../../tests/test_research_container.py) together. Preserve the read-only data mount and private writable notebooks. Test clean builds as well as the running image.

**Sprint 9 planning.** Carry the first-release defaults into the implementation plan, especially long-only positions, session-end exits, FIFO, next-open timing and whole shares. Bring any material changes to Mark. The builder can choose internal module names, indexing, caching and chart tools within the contracts above.
