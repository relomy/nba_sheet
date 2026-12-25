# AGENTS.md

## Working style
- Make the smallest safe change that solves the request; prefer editing
  existing code over adding abstractions, and keep unrelated refactors out.
- Ask before changing downstream outputs or integrations, or anything outside
  this repo (including `dfs-common`, a private git dependency — see
  `docs/TESTING.md`).

## Before reporting completion
Run the completion checks in `docs/TESTING.md`. The `ruff format --check`
gate is mandatory; docs-only changes may skip tests.

## Workflow
For work involving branch or base selection, commits, PRs, review, merge, or
handoff, follow [`docs/WORKFLOW.md`](docs/WORKFLOW.md).

## Further guidance
- **Testing, dependencies, hooks, splitting an over-budget Python file** — `docs/TESTING.md`
- **UI changes** — read `DESIGN.md` first (colour meanings, layout rules, rejected designs), then
  `docs/TESTING.md#ui-changes` (example-data server, UI paths, screenshots)
- **Token budget** (blocked commit or CI check on file size) — `docs/TESTING.md#token-budget`
- **Coding standards** (read during review) — `CODING_STANDARDS.md`

## Agent skills
- Issue tracker — `docs/agents/issue-tracker.md`
- Triage labels — `docs/agents/triage-labels.md`
- Domain docs (`GLOSSARY.md`, `docs/adr/`) — `docs/agents/domain.md`
