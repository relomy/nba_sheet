# NBA Sheet Sheets Service Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace `google_sheets_service` and `DfsDkSheet` inheritance with a repository + domain + `DfsSheetService` that requires a `SheetClient` passed in directly, preserving all ranges, headers, and business logic.

**Architecture:** Add a pure domain module for value building, a repository that wraps `SheetClient` and owns range normalization/default sheet name behavior, and a service that orchestrates reads/writes. Entry points use a `sheets_service.make_sheet_client()` factory and the new service. Remove `services/google_sheets_service.py` and its delegation tests after migration.

**Tech Stack:** Python, pytest, dfs_common.sheets

---

### Task 1: Add domain helpers for lineup and player list values

**Files:**
- Create: `services/dfs_sheet_domain.py`
- Test: `tests/test_dfs_sheet_domain.py`

**Step 1: Write the failing test**

Create `tests/test_dfs_sheet_domain.py` with tests for:
- `build_lineup_values` reproduces the current `DfsDkSheet.build_lineup_values` output for a small input.
- `_build_player_list_values` (or similar) produces the same header + list format used by `write_ignored_players`/`write_required_players`.

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_dfs_sheet_domain.py -v`
Expected: FAIL (module/functions missing)

**Step 3: Write minimal implementation**

Implement `services/dfs_sheet_domain.py`:
- `build_lineup_values(optimal_lineups: dict[str, dict[str, Any]]) -> list[list[Any]]` (logic identical to current).
- `build_player_list_values(players_info: list[str]) -> list[list[Any]]` (builds header + names).

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_dfs_sheet_domain.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add services/dfs_sheet_domain.py tests/test_dfs_sheet_domain.py
git commit -m "feat: add nba sheet domain helpers"
```

---

### Task 2: Add repository + service, migrate DfsDkSheet behaviors

**Files:**
- Create: `services/dfs_sheet_repository.py`
- Create: `services/dfs_sheet_service.py`
- Create: `services/sheets_service.py`
- Modify: `main.py`
- Test: `tests/test_dfs_sheet_service.py`

**Step 1: Write the failing test**

Create `tests/test_dfs_sheet_service.py` that:
- Builds a fake service + `SheetClient(service=fake)`.
- Constructs `DfsSheetRepository` and `DfsSheetService`.
- Verifies ranges and values for:
  - `get_ignored_players`, `get_required_players` (reads range)
  - `write_ignored_players`, `write_required_players` (clear + write ranges)
  - `clear_players` calculations
  - `write_lineups` uses `SheetRanges.ADAM_OPTO_LINEUPS_DEFAULT`
  - `add_last_updated_timestamp` writes to the same cell/range as before

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_dfs_sheet_service.py -v`
Expected: FAIL (modules missing)

**Step 3: Write minimal implementation**

Implement:
- `services/dfs_sheet_repository.py` with `read_range`, `write_range`, `clear_range`, and default sheet name resolution using `get_first_sheet_name` + `normalize_range` (mirrors current `google_sheets_service.Sheet`).
- `services/dfs_sheet_service.py` with methods equivalent to `DfsDkSheet` but no inheritance.
- `services/sheets_service.py` with `make_sheet_client(spreadsheet_id, service=None, credentials_provider=None, logger=None)` and env/default handling as needed.
- Update `main.py` to construct the new service and remove `DfsDkSheet` usage.

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_dfs_sheet_service.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add services/dfs_sheet_repository.py services/dfs_sheet_service.py services/sheets_service.py main.py tests/test_dfs_sheet_service.py
git commit -m "feat: add nba sheet repository and service"
```

---

### Task 3: Remove legacy google_sheets_service and update tests

**Files:**
- Delete: `services/google_sheets_service.py`
- Modify: `services/implementations/dfs_dk_sheet.py` (remove or delete)
- Modify: `tests/test_google_sheets_service.py`
- Modify: `tests/test_dfs_dk_sheet.py`

**Step 1: Write the failing test**

Update tests to use `DfsSheetService` and repository/domain helpers instead of `google_sheets_service.Sheet` and `DfsDkSheet`.

**Step 2: Run tests to verify failures**

Run: `uv run pytest -v`
Expected: FAIL due to removed modules and updated imports

**Step 3: Implement minimal changes**

- Remove `services/google_sheets_service.py` and `services/implementations/dfs_dk_sheet.py`.
- Update tests to target `DfsSheetService` and domain helpers.
- Remove delegation-only tests that duplicate `dfs_common` coverage.

**Step 4: Run full test suite**

Run: `uv run pytest`
Expected: PASS

**Step 5: Commit**

```bash
git add services tests
git commit -m "refactor: remove google_sheets_service and dfs_dk_sheet"
```

---

### Task 4: Final verification

**Files:**
- Test: `tests/`

**Step 1: Run full test suite**

Run: `uv run pytest`
Expected: PASS

**Step 2: Commit (if needed)**

If fixes were required:

```bash
git add services main.py tests
git commit -m "fix: stabilize nba sheet service refactor"
```
