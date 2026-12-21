# Working in trade-o-matic

Mark owns product direction and reviews every pull request. Start at [the roadmap](ROADMAP.md). Open only the row, spec, plan, contract or investigation relevant to the request. Persistent decisions belong in Git. Chat history and Superpowers scratch files are recovery aids.

## Route the request

| Mark asks for | Action |
| --- | --- |
| Status, blockers, next work | Read the roadmap and verify linked PRs or landed changes. Report the first eligible plan and why any higher priority item is waiting. Keep status queries read-only. |
| A capability or priority change | Refine the outcome, requirements, constraints, alternatives, reusable components and measurable acceptance with Mark. Put meaningful choices in the spec. Update the single roadmap. |
| Delivery of an approved plan | Use Superpowers inline delivery as described below. Explicit authorization to implement the agreed design covers routine tasks and fixes. |
| A strategy idea, experiment, backtest, validation, research report or trading notebook | Use [quant-research](.agents/skills/quant-research/SKILL.md). A new objective starts as a charter for Mark. |
| Productionization | Obtain Mark's decision for the exact frozen strategy revision and its independent verdict. Open an ordinary capability plan. Live activation requires a separate explicit release decision. |

## Deliver one capability

1. Inspect the actual implementation, interfaces and tests. Use `brainstorming` and `writing-plans` for significant designs. Store specs and plans in `docs/superpowers/{specs,plans}/`. For a small localized fix, a short requirement and regression case in the PR suffice. Keep material architecture decisions and contract changes with their spec until a shared architecture reference earns its place.
2. Use `using-git-worktrees` and `executing-plans` on a feature branch. Use TDD for behavior changes, systematic debugging for failures, and the existing test entry point. One implementation session is the default. Parallelize independent approved plans only with disjoint ownership, separate Git worktrees and an available reviewer. Check active branches and roadmap claims first.
3. Freeze measurable criteria and the independent test baseline before implementation where feasible. Send one fresh native Codex reviewer the approved requirements, baseline, candidate SHA, changed paths, contracts and test command. Ask it to exercise real entry points, add independent cases in a validation workspace as needed, give **spec and code-quality verdicts**, and cite commands, observations and blocking findings. Check reliability, security, performance and regression exposure in proportion to the change. Bring the reviewer in earlier for order handling, accounting, risk limits or consequential interface changes.
4. The developer fixes the implementation. Only the independent reviewer may propose corrections to its tests. Material criteria changes go to Mark and establish a new baseline. A candidate change requires fresh evidence for affected criteria. Run independent tests and gate logic from the trusted baseline when their integrity is at issue. Roles and worktrees share permissions; use a restricted runner for enforceable isolation. If independent validation is unavailable, record the blocker.
5. Use the active Superpowers remediation limit with a project maximum of two fix/review rounds for a blocking finding. Escalate unresolved defects, substantial architectural disagreement or scope changes with evidence and options. Use `verification-before-completion`, record commands, candidate SHA, verdicts, limitations and debt in the PR, then update the roadmap. The ordinary test command is `python3 -m unittest discover -s tests -v`. Keep future acceptance tests discoverable by this command or update it together with CI.

## Python docstrings

Every Python module, class, function, and method must have a clear docstring that Python's `pydoc` can display. This applies to existing and new code, including private helpers, callbacks, and tests. Describe what the code does in plain language. Explain inputs, results, side effects, and failure conditions where they matter to the reader. Keep docstrings concise and update them whenever the documented behavior changes. Review docstring coverage and accuracy alongside code changes.

## Pull requests and authorization

Mark reviews **every PR** before merge. Every PR lands as **one squash commit** on its target branch. Open the PR with acceptance evidence and leave it open. After any head change, identify the delta, rerun affected checks and return the revision to Mark. Mark performs the squash merge unless he explicitly authorizes Codex to merge that reviewed revision. Never enable auto-merge or push directly to main. When the PR uses Mark's own GitHub identity, his deliberate manual squash merge after review records the decision.

This is a public repository. Commit only material cleared for publication. Keep licensed inputs, proprietary strategies, executed notebooks, logs and secrets in authorized restricted storage. Treat research, historical simulation, broker paper and live as separate environments. Keep order-capable tools and credentials out of research and test sessions. Paper orders, production deployments and live transactions each require authorization for their environment and scope.
