# Testing & Verification

How to run this repo's checks and resolve the most common environment issues.

## Completion checks

Run the relevant checks before reporting a change complete. For a broad change,
run the full suite and the quality script:

```bash
uv sync --all-groups
uv run pytest
scripts/check-quality.sh
```

`scripts/check-quality.sh` is the single source for the py-standard, format, lint,
type, complexity-floor, and ratchet commands; the pre-commit hook runs it too.
Its first step is `py-standard-check --local .` (py-standard, a tag-pinned `dev` dependency), which checks
the Ruff config, ty settings and tool pins, and compares `.venv` with `uv.lock`;
run `uv sync --all-groups` if it reports a stale `.venv`.

CI runs this script as its single quality step (after `uv sync --locked
--all-groups`, so `--local` sees a current `.venv`) with `QUALITY_BASE_REF` set
to `origin/<base branch>` on pull requests (the freshly fetched base, not the
base SHA recorded when the PR was last pushed, so later changes on main are not
blamed on the PR) and `origin/main` on push, where the ratchet compares main with
itself and is a no-op. The checkout uses `fetch-depth: 0` so that ref and its
history are available.

To upgrade py-standard, change the tag in the `py-standard` entry under
`[tool.uv.sources]` in `pyproject.toml` and run `uv lock`. Scripts, hooks and CI
carry no copy of it.

The `test` dependency group is installed by default. The `quality` group is
not, so install all groups before running formatting, lint, type, or complexity
checks.

## Supplying time in tests

`nba_sheet.clock.now` raises `RealClockRead` in tests unless time is synthetic: pass `now=` to the code under
test, or run under `with fixed_clock(<aware datetime>):` (from `tests.clock_lock`; it also decorates a sync test,
and the `frozen_now` fixture applies it at `FIXED_NOW`). `tests/conftest.py` installs the lock once per session, so
a production read costs one function call. `tests/test_clock.py` is the only test that reads the real clock.

Ruff's TID251 bans `datetime.datetime.now`, `datetime.datetime.utcnow`, `datetime.date.today` and `time.time` in `src/`
and `tests/`; only `src/nba_sheet/clock.py` and its test are exempt. `time.monotonic` is fine for durations. The
convention for production code is in the `clock.py` docstring: an entry point reads the clock once and passes `now`
down as a value.

## Optimizer drift test and Node checks

`tests/optimizer_drift/` checks that the browser solver (`web/src/solver.ts`)
and the Python optimizer pick the same lineup on a fixed synthetic pool. It
needs Node, so it carries the `optimizer_drift` pytest marker, which `addopts`
in `pyproject.toml` deselects: plain `uv run pytest` and the CI `verify` job
never run it. Run it explicitly after `npm ci`:

```bash
npm ci
uv run pytest -m optimizer_drift tests/optimizer_drift
```

`.github/workflows/node-checks.yml` (ubuntu only) starts on every pull request.
Its `changes` job matches the changed paths, and two jobs run from that:

- `optimizer-drift` runs the drift test when `web/src/solver.ts`,
  `web/src/model.ts`, `web/src/contests.ts`,
  `src/nba_sheet/services/implementations/optimizer.py`, `optimizer_positions.py`,
  `tests/optimizer_drift/**`, `tests/conftest.py` or the workflow file changes.
  It skips `dfs-common`, so `tests/conftest.py` must not import it at load time.
- `web-tests` runs `npm test` and `npm run build` when anything under `web/`, a
  root package, TypeScript, Vite, Vitest, Wrangler or HTML entry file, or the
  workflow file changes, and also when `changes` fails.

`web-tests` is fit to be a required check: it reports on every pull request.
Keep it that way by leaving the workflow without an `on.pull_request.paths`
filter; a required check from a skipped workflow stays pending.

Software factory runs install the web app (`npm ci` in setup) and run `npm test`
and `npx tsc -b` as checks, so a web change is checked there as well. The drift
test stays outside the factory checks. `vitest.config.ts` collects tests under
`web/` only, so `npm test` ignores spec files inside `.venv`.

## UI changes

Run the example-data dev server (no Worker; `/api` answers 404, so the page
shows `web/fixtures/synthetic-example-snapshot.json`):

```bash
node node_modules/vite/bin/vite.js --host 127.0.0.1
```

A change to what a user sees is one under `web/src/`, `web/public/`,
`web/fixtures/synthetic-example-snapshot.json`, `web/fixtures/synthetic-nfl-*.json`, `index.html` or
`vite.config.ts`. The software factory's browser-review allowlist keeps the
same list; keep the two in step.

The NFL view (NBA / NFL switch) shows `web/fixtures/synthetic-nfl-main.json`, `synthetic-nfl-mini.json` and `synthetic-nfl-showdown.json` on the
dev server, labelled as example data; the deployed build never includes them. They have legal lineups for each
contest (the mini file's kickoffs are in 2099, so its three slates stay listed); the `synthetic-nfl-small-*.json` files are the few-row cases the tests read.

A UI PR shows each changed view in screenshots:

- at 390 px and at 1440 px wide, in the dark theme;
- from example data only. This repo is public: never show real ETR data;
- on phone width, show that the key columns can be read together with the
  player name, without scrolling sideways to match a value to its player.

## Golden browser snapshot

`tests/test_browser_snapshot_golden.py` compares the snapshot builder's output
with `web/fixtures/etr-golden-snapshot.json`, which `web/src/snapshot.test.ts`
also parses. After an intended change, regenerate it and review the diff:

```bash
UPDATE_BROWSER_SNAPSHOT_GOLDEN=1 uv run pytest tests/test_browser_snapshot_golden.py
npm test
```

## Token budget

Policy:

- Tokens are estimated as file bytes divided by 4, rounded up. A file exactly at
  5,000 tokens passes.
- The budget is 5,000 tokens for every file. There are no per-file overrides and
  no grandfathered files.
- Never checked: deleted files, binaries, and files marked `linguist-generated`
  in `.gitattributes` (currently `uv.lock`). Declare generated paths there, not
  in the script.
- Over-budget files are split along a real seam. The failure message gives a
  recipe per kind of file; for Python, see
  [Splitting an over-budget Python file](#splitting-an-over-budget-python-file).

Enforcement:

- Pre-commit hook: `.githooks/pre-commit` runs `scripts/check-token-budget.sh`
  on the staged blobs before `scripts/check-quality.sh`, so a failure stops the
  commit before any uv or quality tool runs. It needs only git and POSIX sh, so
  it works before `uv sync`. Enable it with [Git hook](#git-hook).
- CI: the `token-budget` job in `.github/workflows/ci.yml` runs on pull requests
  only. It checks the files the PR added, copied, modified or renamed against the
  PR base commit. It is a separate job that needs no Python, uv or secrets, and
  it is the backstop because `--no-verify` cannot skip it.

Local invocation (paths are read from the index, so stage changes first):

```bash
sh scripts/check-token-budget.sh                      # staged files, as the hook does
sh scripts/check-token-budget.sh --paths <path>...   # these repo-root-relative paths
sh scripts/check-token-budget.sh --base <base>       # files changed in <base>...HEAD, as CI runs
```

`--base` sizes the changed files from the index too, which matches HEAD in CI
and factory runs. It exits 2 when the diff against `<base>` fails, for example
when `<base>` shares no history with HEAD, rather than passing with nothing
checked.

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
  uv run --with 'pytest-cov==7.1.0' pytest --cov=src --cov-report=term
  ```

  `pytest-cov` is deliberately not a project dependency; `--with` installs it
  into a throwaway environment for this manual check.

## Git hook

Enable the versioned pre-commit hook once per clone:

```bash
git config core.hooksPath .githooks
```

The `commit-msg` hook runs `uv run --frozen py-standard-commit-subject --file "$1"`,
which requires `type(scope): lowercase summary` commit subjects (release-please
keys on the type). CI checks the PR title the same way.

The pre-commit hook runs, in order, `scripts/check-token-budget.sh`,
`scripts/check-web.sh` (below) and `scripts/check-quality.sh`, which performs
the format, lint, type, Xenon, and complexity-ratchet checks. The ratchet compares
the current worktree with `origin/main`. For an intentional local comparison
against another base, override it for one run:

```bash
QUALITY_BASE_REF=HEAD~1 git commit
```

`scripts/check-web.sh` runs `tsc -b`, the type check in CI's `npm run build`,
once per commit when a staged file is under `web/` or is a root package,
TypeScript or Vite config file (the script holds the exact list). Other commits
skip it. It needs no network but does need dependencies; install them
once per clone or worktree, in the repo root (`package.json` lives there):

```bash
npm ci
```

Without `node_modules` the hook fails with that instruction instead of skipping.
The check reads the working tree, not the index, so unstaged edits count.
The repo has no web formatter or linter, so none runs here.

The hook does not run the test suite; run `uv run pytest` for behavioral
verification.

Software factory runs have no `origin/main`. A `.factory.json` check that needs
a base reads it from `${FACTORY_DIFF_BASE:?}`, which fails the check when the
factory supplies none.

## Locked verification

Use `uv sync --locked` or `uv run --locked ...` when verifying that the
lockfile matches `pyproject.toml` without allowing `uv` to rewrite it. This is
the form CI should use.

## dfs-common is a git dependency

`dfs-common` installs from the public `relomy/dfs-common` repo over git; no
GitHub credentials or sibling checkout are needed.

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
