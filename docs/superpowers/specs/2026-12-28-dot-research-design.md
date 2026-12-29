# Research with Dot

**Design for discussion** · [Roadmap](../../../ROADMAP.md) · [Clickable mockup](dot-research-preview.html)

Mark gives Dot a research objective. Dot chooses ideas and asks Codex agents to invent indicators, write original Python strategies and build runnable Jupyter notebooks. Dot decides what to refine or abandon and asks an independent researcher to challenge promising results.

**Decided** — AWS, all infrastructure in CDK or CloudFormation, design review first, then a deployed hello world. Research opens in the Inbox with decisions and notebooks first. Dot directs the research. Mark confirms individual launches when required. The details below are proposed.

## What changes on screen

Open [the HTML file](dot-research-preview.html) locally. Try confirming a run, switching to the journal and previewing a notebook. All examples are synthetic. Refresh to reset.

- **Inbox** shows decisions waiting for Mark, the next experiment and notebooks with their latest review status. One click opens a notebook.
- **Journal** shows the same records in time order, including losses, retries and reasons for stopping. **Weekly brief** summarizes what changed and why.
- **Keep tape-deck local.** Add a Research link beside SQL in the populated catalog and an explicit snapshot export. Opening a page never uploads prices. The signed-in research site can also open directly while the laptop is off.

Before settling the UI, walk through an empty inbox, a data gap, a failed job and a week with no candidate. Record the approved actions here after iteration.

## Where the work runs

```mermaid
flowchart LR
  M[Mark · Research UI] -->|HTTPS| G[API Gateway]
  D[Dot] -->|MCP over HTTPS| G
  D -->|Research assignment| C[Codex agents]
  C -->|Versioned strategy and notebook| P[Private project files]
  P -->|Exact version for this trial| F
  G --> U[UI and API Lambda]
  G --> A[MCP adapter Lambda]
  U --> R[Shared research logic]
  A --> R
  R --> J[(DynamoDB journal)]
  R --> W[Step Functions]
  W --> F[Fargate replay]
  L[Local tape-deck] -->|Explicit export| S[(Private S3 snapshots)]
  S -->|Embedded DuckDB| F
  F --> B[(Private S3 studies)]
  R --> B
  T[Weekly schedule] --> U
```

**One Python package** runs inside both Lambda handlers. The UI calls its HTTP routes, and MCP maps tools to the same operations. This avoids a second network hop and keeps the local NiceGUI app off the internet. Use short requests for discovery and submission. [Step Functions waits for a Fargate task](https://docs.aws.amazon.com/step-functions/latest/dg/connect-ecs.html) while callers poll by ID. Start with one active job per objective. Defer a separate queue, always-on service and Kubernetes until measurements justify them.

**History** starts in the [local SQLite store](../../../README.md#sqlite-database-schema). An exporter reads one consistent snapshot, checks coverage and writes immutable Parquet objects, then publishes a manifest with checksums, source, vintage, calendar and publication delay. Private S3 holds the exact version for each run. [DuckDB](https://duckdb.org/docs/current/guides/network_cloud_storage/s3_import) runs inside the worker. Reuse [price validation](../../../src/trade_o_matic/simulation/prices.py) and require identical snapshot IDs. Isolate confirmation periods in separate objects. Refresh by explicit export.

**State** needs coordinated writes. Use a [DynamoDB transaction](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transactions.html) for charter version, budget reservation, trial and request key. Save immutable notebooks, trade files, HTML and run manifests in S3. Reconcile stranded reservations against workflow history before retry. Keep costs and failures in the journal.

**Original Python** runs only in an isolated research job. Codex saves the strategy and notebook together in private storage. Dot submits their version ID. The service checks that it belongs to the approved study and records the exact files, inputs and limits before launch. Test the handoff with a synthetic strategy. If delegation or isolation is unavailable, show the blocker and stop.

## MCP v1

Use [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports) at `/mcp` with short JSON responses. Test the protocol version supported by the actual client. Publish typed tool schemas with examples and bounds before implementation.

| Tool | Inputs → result | Permission |
| --- | --- | --- |
| `list_datasets`, `get_coverage` | Objective, optional snapshot and range → permitted versions, dates and gaps | data.read |
| `get_history` | Objective, cursor → charter, allowance, prior rules, outcomes and next cursor | research.read |
| `propose_trial` | Charter revision, snapshot, hypothesis, falsifier, strategy and notebook version ID, parent → immutable proposal ID and estimate | research.propose |
| `run_backtest` | Proposal ID → job ID and state, or confirmation needed | research.run |
| `get_run`, `compare_runs` | Job ID or compatible IDs → state, net metrics, benchmark, folds and private study references | research.read |
| `record_decision` | Trial, reason and action → append a refinement, stop or freeze request | research.propose |
| `submit_candidate` | Frozen ID and rationale → independent review ID | research.submit |

Every write includes a request key. Same key and payload returns the original result. Changed payload conflicts. Check the actor, objective, current charter, rights and limits on every call. Reject stale scope, unavailable data and exhausted budgets with a reason. Use opaque references and paged summaries. MCP exposes no interactive Python, raw SQL, order, deployment, approval or holdout tools.

**Identity.** Test Cognito against [MCP authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) early. Check discovery, client registration, code flow with PKCE, [resource binding](https://docs.aws.amazon.com/cognito/latest/developerguide/authorization-endpoint.html), refresh and revoked access. Validate access token signature, issuer, audience, client, expiry and scopes. Give the human UI a separate client. Use least-privilege IAM roles inside AWS. Keep OAuth tokens out of jobs and logs.

**Confirmation.** Test a directed task and a recurring task. [Dot’s app permissions](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot) and [custom MCP access](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) need verification in Mark’s workspace. If prompted, confirm in the client. If a proposal is already saved, Mark can also inspect its exact revision, inputs and cost in the inbox and confirm there. Both paths share one launch per proposal. Edits invalidate confirmation. A permission denial stops the request.

## Dot’s instructions

1. Read the [charter and trial index](../../../.agents/skills/quant-research/templates/charter.md). Mark must approve the objective, scope, dates, benchmark, costs, what would disprove the idea, success criteria and separate exploration and validation limits. Stop on missing approval or data.
2. Explain why an idea might work and check for past attempts. Ask Codex to write and test the Python, including any new indicators. Record the exact entry, sizing and exit rules before the run. Show the same decision code in the notebook.
3. Reserve a trial before launch. Use a pinned image, clean kernel, restricted network, scoped input and output, CPU, memory and time limits. No broker or provider credentials. Record actual usage on every exit. Exact repeats consume compute. Count every distinct variant, including failures.
4. Compare net results with the benchmark and simple alternative on chronological folds. Check drawdown, uncertainty across trials, costs, liquidity, parameter sensitivity and regimes. Refine only for a stated reason within scope. Drop falsified ideas. Pause on missing evidence, changes to scope or exhausted allowance.
5. Freeze code, rule, parameters, protocol and data. Queue the complete trial history for a fresh independent validator with separate access to the reserved period. Mark the revision “awaiting review” until the [verdict and limitations](../../../.agents/skills/quant-research/SKILL.md) arrive. Treat used confirmation data as spent. Flag only supported revisions as promising. Mark alone decides on a separate engineering plan.
6. Record reasons, blockers and evidence after each trial. Link the [notebook and offline evidence](../../../.agents/skills/quant-research/references/reporting.md) or explain why nothing qualified. Revisit deteriorating results only under an approved charter.

## Operating the sandbox

[EventBridge Scheduler](https://docs.aws.amazon.com/scheduler/latest/UserGuide/what-is-scheduler.html) compiles the journal into one private brief per week via Lambda. Include failures, remaining allowance and pending reviews even if Dot missed a session. Scheduling a report grants no launch rights. Pause stops new work. Emergency stop also cancels active jobs and verifies termination.

Prefer Python CDK for reuse with this project. Direct CloudFormation is simpler for a single small stack. Include bootstrap, roles, alarms, retention and teardown in infrastructure code. Use a local profile only for authorized bootstrap. Keep secrets out of Git and images.

Extend [PR checks](../../../.github/workflows/checks.yml) with offline synthesis and policy tests. A separate protected GitHub Actions environment deploys reviewed main via [OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) with trust restricted to this repository and environment. Show the change set. Check the deployed SHA, roll back failures and preserve private data. Keep the README to setup, smoke test, cost controls, stop and recovery steps.
