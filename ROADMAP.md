# Product vision and roadmap

Give Mark a reproducible path from historical market observations through strategy research, validation, portfolio risk controls and eventually supervised automated execution across instruments. Near-term success means reconstructing what a strategy could have known at decision time and replaying its decisions. Execution integrations follow data integrity and risk controls.

## Select work

Rows are in proposed priority order. A **capability** names the outcome. A **plan** is one independently deliverable change with its own ID, criteria, and hard prerequisites. Engineering tasks live in the linked plan. For a new item, record the spec/plan and Mark's approval reference before selecting it. Pick the first approved, unclaimed, unblocked plan whose required inputs and dependencies have landed on the target branch. A proposed item may be shaped with Mark. If none qualifies, report why.

Use proposed, approved, active, blocked, verified and integrated. Record the owner branch for active work, blockers with an unblock action, and debts with an owner or follow-up ID. At acceptance record the candidate SHA and evidence link. For integration use the merged PR and its squash commit on the target branch; feature commits may have different IDs. Refresh this document when scope, priority, dependencies or a material decision changes.

| Plan | Capability and deliverable | Depends on | Approval, status and evidence |
| --- | --- | --- | --- |
| FW-01 | Project steering, research protocol and review gates | Initial README | Mark approved the simplified framework. [Spec](docs/superpowers/specs/2026-12-06-project-framework-design.md) · [Plan](docs/superpowers/plans/2026-12-06-project-framework.md). Branch `codex/project-framework`. Use its PR for evidence and landing state. |
| DATA-01 | Historical data management. Read an instrument's observations as known at a requested timestamp | FW-01 landed, authorized data or redistributable test fixture | Proposed. Decide the first dataset, rights, timestamp semantics and contract with Mark. |
| SIM-01 | Backtesting. Replay ordered observations with deterministic decisions, fees and portfolio accounting | DATA-01 contract and fixtures | Proposed. Define clock, fill assumptions and reconciliation cases. |
| RES-01 | Quantitative research. Reproduce one approved hypothesis on real historical observations | DATA-01, SIM-01, permitted data and approved charter | Proposed. No strategy or research objective selected. |
| RISK-01 | Portfolio and risk management. Verify sizing, exposure limits and failure behavior | SIM-01 accounting contract | Proposed. Define risk limits and failure scenarios with Mark. |
| EXEC-01 | Provider and brokerage integration. Demonstrate controlled paper execution and reconciliation | SIM-01, RISK-01, approved paper environment | Proposed. Select a provider and account boundary. Live deployment is a separate decision. |

## Architecture and outstanding work

At bootstrap the repository has no application interfaces, datasets, backtester or broker connection. When an interface lands, link its actual definition and contract tests from the owning row. Add an architectural decision record only when a choice spans capabilities or would be costly to reverse. No product plan after FW-01 has implementation approval. The proposed order is editable.
