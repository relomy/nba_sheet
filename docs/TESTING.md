# Testing & Verification

How to run this repo's checks and resolve the most common environment issues.

## Completion checks

Run the relevant checks before reporting a change complete. For a broad change,
run the full suite:

```bash
uv sync --all-groups
uv run pytest
uv run --group quality ruff format --check .
uv run --group quality ruff check
uv run --group quality ty check
uv run --group quality xenon --max-absolute C src
uv run --group quality complexity-ratchet --base origin/main --worktree
```

The `test` dependency group is installed by default. The `quality` group is
not, so install all groups before running formatting, lint, type, or complexity
checks.

## Git hook

Enable the versioned pre-commit hook once per clone:

```bash
git config core.hooksPath .githooks
```

The hook runs `scripts/check-quality.sh`, which performs the format, lint, type,
Xenon, and complexity-ratchet checks before each commit. The ratchet compares
the current worktree with `origin/main`. For an intentional local comparison
against another base, override it for one run:

```bash
QUALITY_BASE_REF=HEAD~1 git commit
```

The hook does not run the test suite; run `uv run pytest` for behavioral
verification.

## Locked verification

Use `uv sync --locked` or `uv run --locked ...` when verifying that the
lockfile matches `pyproject.toml` without allowing `uv` to rewrite it. This is
the form CI should use.

## dfs-common is a git dependency

`dfs-common` installs from `relomy/dfs-common` over git; no sibling checkout
is needed. This requires non-interactive GitHub read access to the private
repo: a git credential helper for local dev (e.g. `gh auth login`), the
session's repo scope for Claude/Codex cloud sessions, and the
`DFS_COMMON_CHECKOUT_TOKEN` secret (rewritten into a git `insteadOf` URL) for
CI — see `.github/workflows/ci.yml`.

If dependency installation fails with a Git authentication error, fix the
credential source rather than cloning a sibling repository as a workaround.

## Explicit dependency refreshes

Routine `uv sync` and `uv run` commands use the commit recorded in `uv.lock`;
they do not silently advance the `dfs-common` dependency.

To intentionally refresh it:

```bash
uv lock --upgrade-package dfs-common
uv sync
uv run pytest
```

Review and commit the resulting `uv.lock` change only after the refreshed
dependency has been tested.

## Temporary local editable-path override

While actively developing unpublished changes in `dfs_common`, a temporary
editable sibling path may be used in `[tool.uv.sources]`:

```toml
dfs-common = { path = "../dfs_common", editable = true }
```

Revert that override and regenerate the lockfile before committing so normal
local, CI, and cloud runs continue to use the git dependency.
