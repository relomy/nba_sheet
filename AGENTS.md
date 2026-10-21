# AGENTS.md

## Scope
Apply these instructions for all work under `nba_sheet/`.

## Repository Facts
- Stack: Python
- Python: `>=3.11,<3.12`
- Package manager / runner: `uv`
- Source code: `src/`
- Tests: `tests/`
- Dependency: `dfs-common` from `relomy/dfs-common` (git dependency tracking
  `main`; see `pyproject.toml:[tool.uv.sources]`)

## Working Style
- Make the smallest safe change that solves the request.
- Prefer editing existing code over adding new abstractions.
- Avoid unrelated refactors.
- Ask before changing behavior that affects downstream workflows.

## Dependency Groups
`pyproject.toml:[dependency-groups]` splits development dependencies in two:
- `test` (default group — plain `uv sync` installs this): `pytest`. This is
  all a deployment/runtime host (e.g. a sync script that only runs tests)
  needs beyond the runtime dependencies.
- `quality` (not installed by default): `ruff`, `ty`, `xenon`, and
  `complexity-ratchet`. Install with
  `uv sync --all-groups` (or `--group quality`) before running any lint/type/
  complexity command.
- Complexity ratchet: `uv run --group quality complexity-ratchet --base origin/main --worktree`.
- Complexity floor: `uv run --group quality xenon --max-absolute C src`.

## Default Commands
Use these unless blocked by an environment issue:
1. `uv sync --all-groups`
2. `uv run pytest`
3. `uv run --group quality ruff format --check .`
4. `uv run --group quality ruff check`
5. `uv run --group quality ty check`

## dfs-common Dependency

`dfs-common` installs from `relomy/dfs-common` over git; no sibling checkout
is needed. This requires non-interactive GitHub read access to the private
repo: a git credential helper for local dev (e.g. `gh auth login`), the
session's repo scope for Claude/Codex cloud sessions, and the
`DFS_COMMON_CHECKOUT_TOKEN` secret (rewritten into a git `insteadOf` URL) for
CI — see `.github/workflows/ci.yml`.

`uv sync` installs whatever commit `uv.lock` has recorded — it does not
silently advance to newer `main` commits. To refresh:

```bash
uv lock --upgrade-package dfs-common
uv sync
uv run pytest
```

Commit the resulting `uv.lock` diff once the refreshed dependency has been
tested. Use `uv sync --locked` (or `uv run --locked ...`) for verification
that must fail on lockfile drift instead of rewriting it (this is what CI
runs).

For temporary local development against unpublished `dfs_common` changes,
`[tool.uv.sources]` can be swapped for an editable sibling path
(`{ path = "../dfs_common", editable = true }`) — revert it before committing.

## Change Boundaries
- Keep edits in this repository unless the user explicitly asks for cross-repo changes.
- If a fix appears to require changes in `dfs_common`, stop and ask first.

## Verification Before Completion
Before claiming completion:
1. Run relevant tests for touched functionality.
2. Mandatory pre-merge gate: run `uv run ruff format --check .` with the same priority as tests.
3. Run lint and type checks relevant to touched files.
4. For docs-only changes, tests may be skipped; still run formatting/lint/type checks that are relevant.
5. Report any failing checks with exact commands and failure summaries.

## Commit Message Style
- Required format: `type(scope): short summary`
- Use lowercase `type` (`feat`, `fix`, `test`, `docs`, `chore`, etc.)
- Keep summary imperative and concise.
- Non-conforming commit messages are not allowed.

## Output Expectations
In the final response, include:
1. What changed (files and behavior).
2. What commands were run.
3. What passed or failed.
4. Any follow-up risk or next step, if applicable.

## Further repository guidance

Read these when the task calls for them:

- **Testing and verification** — `docs/TESTING.md`: completion checks, locked
  `uv` verification, and `dfs-common` authentication guidance.
- **Code conventions** — `docs/CONVENTIONS.md`: repository boundaries and
  file-splitting guidance.
- **Coding standards** — `CODING_STANDARDS.md`: module seams, injected I/O,
  public-interface tests, and exact-output assertions.
- **Delivery workflow** — `docs/WORKFLOW.md`: commit message format and
  handoff report.

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues; use the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the default labels `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repo using root `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.
