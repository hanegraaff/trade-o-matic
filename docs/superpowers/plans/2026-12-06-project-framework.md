# Project Framework Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. Keep one fresh reviewer for whole-branch acceptance.

**Goal:** Make the approved steering, roadmap, research procedure and review policy usable from a fresh checkout.
**Architecture:** Root steering routes to a roadmap, existing Superpowers skills and a single project research skill. Ordinary tests check portable repository invariants.
**Tech Stack:** Git, Markdown, standard-library Python 3.11+ and GitHub pull requests.
**Spec:** [Framework acceptance criteria](../specs/2026-12-06-project-framework-design.md)

## Global Constraints

All custom configuration and knowledge are repository-local. Mark reviews each PR and every merge uses squash. No strategy execution, broker access, release or global configuration change belongs to this plan.

## Review Focus

Check readiness after squash, changed heads after review, absent historical interfaces, a reused confirmation period and accidental publication of notebook outputs.

### Task 1: Route product and delivery work

- [ ] From a clean checkout, try to identify the next authorized plan and the ownership of failing acceptance criteria.
- [ ] Write `AGENTS.md`, `ROADMAP.md`, README entry points and the PR template. Keep task detail in this plan and record readiness only in the roadmap.
- [ ] Walk through A1–A3 and the transition from reviewed branch to landed squash commit.

### Task 2: Route and record an investigation

- [ ] Exercise a used holdout and exhausted budget scenario against the starting README.
- [ ] Add one `quant-research` skill with a charter and run record. Include a separate validator and promotion decision.
- [ ] Repeat the scenario with the skill and evaluate A4 and A6.

### Task 3: Verify a reviewable branch

- [ ] Add ordinary repository acceptance tests and a PR check. Exercise negative fixtures and the authored checkout.
- [ ] Have a fresh reviewer test the candidate against A1–A6. Resolve blocking findings and rerun the checks.
- [ ] Prepare a PR with commands, revision and verdicts for Mark's squash-merge review.
