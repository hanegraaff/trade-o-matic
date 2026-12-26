---
name: quant-research
description: Use when proposing, resuming, running or independently validating a trading hypothesis, historical experiment or backtest, or evaluating a candidate for productionization in trade-o-matic. Also use for trading research reports and walkthrough notebooks.
---

# Quantitative research

Choose the entry point from the request and investigation record. The coordinator can do the research inline. Assign a fresh native subagent to independently evaluate a material conclusion or proposed strategy. Use existing Superpowers engineering skills for changes to reusable application components.

| Entry point | Start with | Return |
| --- | --- | --- |
| New objective | Mark's question and the [charter](templates/charter.md) | Testable charter and an objective decision for Mark |
| Resume or run | Approved charter, trial index and remaining allowance | [Run record](templates/run.md), updated trial history and conclusion within the approved scope |
| Validate | Frozen candidate, protocol revision, all trials and permitted confirmation data | Independent verdict, commands, reproduced results and limitations |
| Promote | Frozen definition, research report and validator verdict | Mark's productionization decision and, if approved, an ordinary engineering plan |

## Reports and notebooks

For study output, follow [the reporting guide](references/reporting.md) and use [the house stylesheet](assets/report.css). Lead every completed historical study with its runnable Jupyter notebook. Include the standard performance report at the top, preserve the decision code and link its trade records and offline HTML companion. Show executions directly on the instrument price chart. Label a proposal, coverage check or blocked run separately. Preserve source records, trial history and negative results when revising presentation.

## Charter and storage

Use `research/<objective-id>/charter.md` for public-safe work. Copy the charter template there. Keep run records in that investigation's `runs/<run-id>.md`, clean notebook source alongside the charter, and a concise final `report.md`. Put confidential investigations and restricted inputs/outputs in approved private storage. Use public pointers or hashes only when disclosure is permitted. Look up the existing objective before starting a new one. Missing charter, approval or data is a specific blocker to execution.

Mark approves the objective, admissible scope and budget. Record the approval reference, economic mechanism, mathematical or algorithmic signal, universe, decision/fill times, portfolio rules, benchmark and falsifier. Predeclare the chronological splits, primary metrics, evaluation tolerances and costs before confirmation. Select asset-specific assumptions. For example, evaluate equity listings and delistings, corporate actions, session boundaries, liquidity and execution costs. Specify the input's as-of time and vintage, including revisions.

## Execute within scope

1. Record the next run and reserve its budget in the charter's trial index before launch. Run one investigation writer at a time. Count all variants, including discarded ones, across sessions and branches. Record failed and aborted attempts and their actual resource use. An exact rerun consumes compute but adds no distinct variant. Keep validation capacity separate.
2. Use authorized historical inputs through established application readers and replay interfaces when available. Identify missing interfaces in the roadmap. Explicitly label fixture exercises and purely theoretical analysis. Executed market-performance claims require real historical inputs and retained run evidence.
3. Run a clean Jupyter kernel from the recorded environment with a reproducible command, immutable code and configuration. Enforce the run timeout and supported compute limits in the chosen runner. Avoid order-capable connectors and credentials, including inherited ones. If execution isolation or a required resource bound cannot be provided, stop before execution.
4. Train and transform on prior data only. Address leakage, look-ahead, survivorship, missing observations, data revisions, overlapping labels and applicable walk-forward design. Model fees, spreads, slippage, liquidity, fill delay, capacity and relevant financing. Compare net results to the declared benchmark and simple alternative. Report exposure, turnover, drawdown depth/duration, volatility and suitable risk-adjusted metrics with units. Examine uncertainty, multiple testing, parameter sensitivity and regimes.
5. Write the run record, artifacts, command, exit status, actual consumption and disposition. Preserve null and unfavorable outcomes. Refine only within the charter. At exhaustion, stop exploration and report what the existing evidence supports. Escalate material methodology or objective changes, unresolved data issues, contradictory evidence requiring redirection, or a proposed budget increase.

## Independent validation and promotion

Freeze the strategy, code, parameters, protocol and data identities before releasing the confirmation period. The researcher provides the candidate and the complete trial history. The validator independently replays a clean run within declared tolerances, inspects timestamp alignment and accounting, stresses plausible costs and challenges the economic rationale and selection process. Record what each agent actually executed. Treat a holdout used to select or retune as spent. A revised candidate needs fresh confirmation evidence.

The validator records **supported within scope**, **rejected**, **inconclusive** or **blocked**, with evidence and limitations, in the report. Distinguish theoretical analysis, executed experiments and independently reproduced findings. Record lessons even when the investigation ends without a candidate.

Only Mark can approve a specific candidate for productionization. Link its version and verdict to an ordinary Superpowers engineering plan covering research/replay/production parity, risk limits, stale inputs, reconciliation, recovery and a controlled-validation decision. Broker paper requires separate environment authorization. A live decision specifies release, account, limits, monitoring and rollback. A research charter grants no order or deployment authority.
