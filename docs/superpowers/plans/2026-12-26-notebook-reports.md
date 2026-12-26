# Notebook performance report implementation plan

> **For agentic workers:** Use superpowers:executing-plans inline. Track progress with the checkboxes below.

**Goal** — Make the same bottom-line-first performance report available to every simulation notebook.

**Architecture** — Add a read-only renderer to the simulation package. Feed the existing orders, fills, matches, bars and equity points to scoped HTML and inline SVG. Display in Jupyter and support an offline copy.

**Tech stack** — Python, Decimal, pandas, JupyterLab, HTML, CSS, SVG, unittest, Chromium.

**Spec** — [Notebook performance report](../specs/2026-12-26-notebook-reports-design.md).

## Global Constraints

Use synthetic fixtures, the existing accounting model and visible notebook rules. No provider calls, additional chart service or credentials. Base d8c4216. Use python3 -m unittest discover -s tests -v throughout.

## Review Focus

- A loss after fees must retain its sign and exact reconciliation.
- Simultaneous exits must preserve distinct fill IDs and final quantity.
- Changing selection between symbols must keep the portfolio summary fixed.
- Untrusted rule text must render as text.
- An empty run must still explain the result.

### Task 1: Render a completed run

**Files** — src/trade_o_matic/simulation/reporting/ with __init__.py, plots.py and style.css, pyproject.toml, tests/test_reporting.py.

**Interfaces** — performance_report(sim, *, title, entry, size, exit) returns a detached display object with _repr_html_() and to_html().

- [ ] Write synthetic reconciliation, timing, selection, accessibility and safety tests. Run python3 -m unittest discover -s tests -p test_reporting.py -v and observe the missing report.
- [ ] Render net and gross series, rule text, a closed-match table and linked session charts. Use a single shared chart per symbol and session.
- [ ] Run the focused tests and full suite. Verify the $97.90 example, half-cent and negative numbers, zero trades, partial and forced matches, script escaping and keyboard navigation. Commit the renderer and tests.

### Task 2: Standardize delivery in Jupyter

**Files** — apps/jupyter/simulation.ipynb, .dockerignore, tests/test_research_container.py, README.md, ROADMAP.md, .agents/skills/quant-research/{SKILL.md,references/reporting.md}.

**Interfaces** — The teaching notebook uses Task 1 and the existing simulator. Keep the notebook primary and make HTML a portable companion.

- [ ] Extend the offline integration test to inspect the report and both marker timestamps, and run it before changing the notebook. Expect the missing report.
- [ ] Update the teaching notebook, build allowlist, study instructions and roadmap together. Keep example and saved data paths explicit.
- [ ] Run TAPE_DECK_TEST_DOCKER=1 python3 -m unittest discover -s tests -v. Verify both kernel runs, inspect desktop and narrow presentations and commit. Record reviewer verdicts and checks in the PR.

## Delivery

Review against the spec and frozen synthetic cases. Return the branch for Mark's review with a link from the roadmap.
