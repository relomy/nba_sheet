# NBA Sheet Sheets Service Design

**Date:** 2026-02-07

## Goal
Refactor `nba_sheet` Sheets wrappers to require a `SheetClient` passed in directly and remove `google_sheets_service`, while preserving all sheet ranges, headers, and business logic.

## Non-Goals
- No changes to sheet ranges, headers, or outputs.
- No changes to partial vs exact sheet lookup semantics.
- No new dependencies.

## Current State
- `services/google_sheets_service.Sheet` wraps `SheetClient`, handles `normalize_range` and default sheet name.
- `services/implementations/dfs_dk_sheet.DfsDkSheet` subclasses `Sheet` and holds business logic.

## Proposed Architecture
- **Domain module (`services/dfs_sheet_domain.py`)**: pure functions for value formatting and any range helpers (e.g., `build_lineup_values`, `build_player_list_values`).
- **Repository (`services/dfs_sheet_repository.py`)**: wraps `SheetClient` for IO and owns normalization and default sheet name behavior (mirrors current `google_sheets_service.Sheet`).
- **Service (`services/dfs_sheet_service.py`)**: orchestrates reads/writes using repository + domain helpers. This replaces `DfsDkSheet` as the public API.
- **Factory (`services/sheets_service.py`)**: builds `SheetClient` with env/default handling and credentials provider; supports injection of a fake `service` in tests.

## Data Flow
`main.py` constructs a `SheetClient` via `make_sheet_client()`, then builds `DfsSheetRepository` and `DfsSheetService`. All existing functions use the service methods instead of `DfsDkSheet` methods. Range constants remain in `services/sheet_config.py` and are used directly by the service or domain helpers.

## Error Handling
Unchanged: missing credentials or service account files still raise from `dfs_common.sheets.service_account_provider` at client construction time. Repository/service do not swallow exceptions.

## Testing Strategy
- Remove delegation-only tests for `google_sheets_service.Sheet`.
- Add tests for domain helpers (pure value construction).
- Add service tests that verify ranges and outputs using a fake `SheetClient(service=fake)`.
- Update entrypoint tests to patch the `make_sheet_client` factory and service construction.

## Cleanup
- Remove `services/google_sheets_service.py` after all call sites and tests are migrated.
