# Notebook performance report

Mark wants the bottom line first, followed by inspection of any trade. A notebook is the primary research artifact. A reader should be able to compare two experiments without learning a new layout, and trace a number from portfolio P&L to the decision and execution. Keep the Sprint 9 model and plain Python strategy intact.

## Approaches

| Approach | Benefit | Cost |
| --- | --- | --- |
| Ad hoc display cells | Easy to customize | Every experiment chooses different metrics and conventions. |
| Shared inline report, selected | One call, consistent reading order, works offline and travels with the notebook | Include chart data for traded sessions in the output. |
| Separate dashboard | Flexible filtering across studies | Requires another application and separates evidence from the executable rule. |

## Reading order and contract

1. Lead with cumulative net USD and return. Show starting and ending equity, gross less actual charges, maximum peak-to-trough decline and closed FIFO matches. Draw the full account's net and gross P&L with a zero line, calendar labels and a distinct dashed comparison. Include flat sessions and intraday marks. Each value is taken from the run. Gross adds back paid costs to that same path.
2. State the author-supplied entry, sizing and exit rules, then actual timing and cost assumptions. Require explicit text. A Python rule can contain arbitrary logic. Keep the code visible for checking it.
3. Show chronological closed matches with instrument, local date/time, quantity, prices, charges and net dollars. Totals reconcile before display rounding. Identify partial matches by both fill IDs. Keep all rows accessible with a sticky header and keyboard selection. Explain rejections and empty runs.
4. Select the first match initially. Changing rows selects its session and highlights its legs. Align the instrument's price chart and a step plot of actual shares. Separate request times from filled prices. Chart each real fill once, distinguish system sales and group coincident markers with a readable execution list. No invented signal prices. Keep a visible route to the table.

The builder chooses a separate reporting module, scoped HTML, inline SVG and native controls to avoid widget servers and external scripts. Require a completed run. Escape user content. Work on detached results with no data reads, writes or model changes. Use the same report for optional offline HTML. Keep original evidence, inputs, study-specific comparison and validation sections in the notebook workflow.

## Acceptance

From the synthetic example, show +$97.90 net, +0.98%, $100 gross, $2.10 fees, 10 shares only between 10:30 and 11:15, and requests at 10:15 and 11:00 New York time. Verify losses, sub-cent amounts, FIFO splits, concurrent fills, rejections, idle and empty sessions, keyboard and narrow layout, repeatable offline execution and unchanged balances. Keep private histories and executed outputs out of Git.
