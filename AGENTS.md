# AGENTS.md

## Working style
- Make the smallest safe change that solves the request; prefer editing
  existing code over adding abstractions, and keep unrelated refactors out.
- Ask before changing downstream outputs or integrations, or anything outside
  this repo (including `dfs-common`, a private git dependency — see
  `docs/TESTING.md`).

## Before reporting completion
Run the completion checks in `docs/TESTING.md`; `ruff format --check` is a
mandatory gate alongside tests. Docs-only changes may skip tests.

## Commits
`type(scope): short summary`, lowercase `type`, imperative summary.

## Branches
- No merge commits. Feature branches rebase onto their integration branch and
  are merged with `git merge --ff-only`.
- One PR per spec, opened when the spec's work is complete.

## Handoff
State what changed (files and behavior), the commands run, what passed or
failed with exact failure summaries, and any follow-up risk.

## Further guidance
- **Testing, dependencies, hooks, splitting an over-budget Python file** — `docs/TESTING.md`
- **Token budget** (blocked commit or CI check on file size) — `docs/TESTING.md#token-budget`
- **Coding standards** (read during review) — `CODING_STANDARDS.md`

## Agent skills
- Issue tracker — `docs/agents/issue-tracker.md`
- Triage labels — `docs/agents/triage-labels.md`
- Domain docs (`GLOSSARY.md`, `docs/adr/`) — `docs/agents/domain.md`
