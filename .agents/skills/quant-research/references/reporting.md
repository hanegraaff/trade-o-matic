# Trading study delivery

Use this guide for a completed study or a presentation revision. Respect the approved protocol and publication rights. A chart or replay of old trades never creates fresh confirmation evidence.

## One offline report

Use one private `<study>.html` as the entry point. Inline [report.css](../assets/report.css), charts and interactions. Keep the light background, navy text, green rule, system type, generous spacing and compact tables. Use `main`, a small `header` with instrument or universe, mode and dates, a question as `h1`, then a lead paragraph. Wrap wide tables in `.scroll`. Use `figure` for charts, `#curve` for the account chart, `#day` and `#balances` for its date control and readout, and `#fills` for the scrolling ledger. Escape text and serialize data safely. Work offline without a CDN, server, token or absolute machine path.

- Lead with net dollars and return, starting and ending equity, completed trades, daily frequency including idle sessions, the reserved period result and independent verdict. Explain whether the reserved number is already included. A proposal or blocked run states what remains unmeasured.
- Show what happened to the money. Plot account value against the declared alternatives, mark the reserved dates and let the reader inspect a date. Explain gross P&L, costs and net. Include monthly results, drawdown, cadence and contributions where meaningful. Define units, denominators, assumptions, rounding and uncertainty in plain language.
- Explain the idea and rules in trading order. Walk through the first actual example with the decision, both executions, costs and net. Explain what helped or hurt, the strongest comparison, limitations and validation. End with **How we chose this approach**, the alternatives considered and linked citations for sources actually used.
- Offer filters by period, instrument and outcome with counts and net from unrounded rows. Link to CSV, the full notebook, Docker instructions and readable HTML copies of the plan, rules, run records and independent review. Keep underlying records and checksums. Clearly label any coverage-only files.

## Show each execution on its own price series

Draw the instrument’s candles or price line. Place an upward green **Buy** and downward orange **Sell** at actual fill times and prices. Include time zone, leg labels, price, quantity and net result. Use shape and text as well as color. Keep signal time distinct. A chart of account value alone cannot show a stock’s execution price.

Give every trade a route from its ledger row to the right symbol and date range, with a visible return to the ledger. A selector or previous and next controls can reuse one chart. Show enough surrounding prices to judge the move and include both sessions for an overnight trade. Handle simultaneous fills without hiding one, and use the fill ID to avoid drawing a split lot twice. Show only actual legs of open positions. Rejections get no markers. If there are no trades, explain why and keep an empty ledger. Never invent bars or fills.

## A notebook Mark can read and rerun

Start with the result and useful charts already visible. Pair short Markdown explanations with **visible, executable** Python for each trading decision. Walk through reading and checking prices, computing signals with information available then, ranking or skipping, sizing, buying, selling, updating holdings and cash, and reconciling P&L and trades. Hide long setup and drawing helpers if useful. Keep the decision logic visible. Use real available APIs. Identify proposed syntax separately.

Follow one example through the calculation that produced the ledger. Show intermediate values and an annotated price chart. Include account value, costs, monthly results and drawdown where relevant. Provide a simple way to inspect another trade. Keep outputs readable on first open without requiring notebook trust or third-party widgets. Label a saved result with its run and distinguish it from recalculated values.

Put the full notebook and authorized inputs in the configured private Jupyter directory. Check for user edits before replacing an existing notebook. Pin the study’s own inputs independently of a changing working database. Use relative paths and explain how to restore a missing snapshot. Preserve the frozen source and original outputs. Use versioned presentation copies and record any replays against the remaining allowance.

## Before handing over

- Verify the delivered file in a clean, bounded, offline kernel with the local Docker image and mount layout. Check that Run All succeeds without provider credentials. Compare the ledger, costs, dates and totals with the frozen evidence. State any unverified step.
- Test local links, desktop and narrow layouts, filters and chart selection. Check marker side, symbol, timestamp, quantity and price against actual fills. Check idle and no-trade behavior when present. Make sure the report, CSV and notebook agree.
- Link the main report and the full notebook first. Include the confirmed local Jupyter URL when available, without authentication secrets. Keep licensed data, account details and executed outputs private.
