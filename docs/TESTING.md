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

## Splitting an over-budget Python file

Split along a real seam, then prove the split moved code without changing
behavior.

- Test file: two commits. Commit 1 is a pure move. Commit 2 cleans up within the
  area (dedupe helpers, one home for shared builders, rename, simplify).
- Source file: one commit, a pure move.
- The original module stays the public surface: re-export moved names so
  existing imports keep working.
- A name that tests patch stays in the module they patch it on.
- A function above the complexity floor stays in its original module.
- Prefer sibling modules over converting a module to a package.
- Test files become siblings `tests/test_<area>_<focus>.py`. Shared plain
  helpers and fakes go in `tests/<area>_helpers.py`, imported as
  `tests.<area>_helpers` (see `tests/lineup_notification_helpers.py`). A fixture
  stays in the file that uses it, or in the helper module when several files
  share it.
- Merging helpers duplicated across areas is out of scope.

### Pure-move check

Run it by hand for each split commit; `<base>` is the commit before the split.

```bash
git worktree add ../split-base <base>
(cd ../split-base && uv run pytest -o addopts="" --collect-only -q) | rg '::' | sed -E 's/.*:://; s/\[.*\]$//' | sort > /tmp/names.base
uv run pytest -o addopts="" --collect-only -q | rg '::' | sed -E 's/.*:://; s/\[.*\]$//' | sort > /tmp/names.head
git worktree remove --force ../split-base
diff /tmp/names.base /tmp/names.head
git grep -hE '^[[:space:]]*assert([^[:alnum:]_]|$)' <base> -- tests | sed -E 's/^[[:space:]]+//' | sort > /tmp/asserts.base
git grep -hE '^[[:space:]]*assert([^[:alnum:]_]|$)' HEAD -- tests | sed -E 's/^[[:space:]]+//' | sort > /tmp/asserts.head
diff /tmp/asserts.base /tmp/asserts.head
uv run pytest
```

Pass when:
- Test split, commit 1: both `diff`s print nothing (same collected test names
  and the same multiset of `assert` lines, wherever they live) and the full
  suite is green.
- Test split, commit 2: the suite is green; assertions may change.
- Source split: the assert `diff` prints nothing, the full suite is green, and
  the source module's coverage is not down. Measure coverage at `<base>` and at
  HEAD, and compare the module's total with the total of its new siblings:

  ```bash
  uv run --with pytest-cov pytest --cov=src --cov-report=term
  ```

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
