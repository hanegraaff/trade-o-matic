# trade-o-matic

A project for building and independently validating automated trading capabilities. The repository currently contains the development and research framework.

| Start here | What it answers |
| --- | --- |
| [Roadmap](ROADMAP.md) | What is approved, what depends on it, and what is eligible next? |
| [Project steering](AGENTS.md) | How does Codex deliver a capability, verify it and prepare a PR for Mark? |
| [Quantitative research skill](.agents/skills/quant-research/SKILL.md) | How do we scope, run, challenge and record a strategy investigation? |

Open this checkout as the project in Codex with native subagents and Superpowers available. The bootstrap used Superpowers 7.0.1. Confirm `executing-plans` and the local `quant-research` skill are discoverable. If a client omits the project skill, open its linked instructions directly. Report any missing engineering dependency before relying on it. Custom steering and skills travel with this repository.

Run `python3 -m unittest discover -s tests -v` from the repository root with Git and Python 3.11+. The same command runs for PRs. It checks relative Markdown links in the supported inline format, designated ignored files already tracked by Git, and notebook output hygiene. Manual review still covers data rights, source text, secrets and strategy IP.

All PRs go to Mark for review and land by squash merge. Repository steering supplies the policy. GitHub administrators can enforce the merge method in repository settings by allowing squash merging alone.
