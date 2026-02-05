# Documentation Refresh Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan.

**Goal:** Update repo documentation to match the current codebase without inventing behavior. (`main.py:main`, `pipeline.py:run_pipeline`)

**Architecture:** Documentation will mirror the runtime entrypoints (CLI and scheduler), the pipeline stages, configuration/credentials, outputs/caches, and sheet layout/ranges. (`main.py:main`, `main.py:parse_arguments`, `the_scheduler.py:start_scheduler`, `pipeline.py:run_pipeline`, `services/sheet_config.py:SheetNames`, `services/sheet_config.py:SheetRanges`)

**Tech Stack:** Python project metadata and dependencies live in `pyproject.toml`; tests are executed with `pytest`. (`pyproject.toml:[project]`, `pyproject.toml:[dependency-groups].dev`)

### Task 1: Inventory + Plan Doc

**Files:**
- Create: `docs/plans/2026-02-05-docs-refresh.md`

**Step 1: Write the inventory + mismatch list + plan**
Include only behaviors grounded in code symbols and add TODOs for any unclear behavior. (`main.py:main`, `pipeline.py:run_pipeline`)

**Step 2: Commit**

```bash
git add docs/plans/2026-02-05-docs-refresh.md
git commit -m "docs: add documentation inventory and plan"
```

### Task 2: Repo Overview + Run Instructions

**Files:**
- Create: `README.md`

**Step 1: Document entrypoints and execution paths**
Describe CLI usage (`--force-update`) and scheduler entrypoint. (`main.py:parse_arguments`, `main.py:main`, `the_scheduler.py:start_scheduler`, `the_scheduler.py:schedule_tasks`)

**Step 2: Document pipeline flow**
Summarize the stages and decisions in `run_pipeline`. (`pipeline.py:run_pipeline`)

**Step 3: Document notifications behavior**
Describe config switches and Discord sending behavior. (`main.py:setup_services_and_config`, `main.py:handle_notifications_and_changes`, `bot/discord.py:Discord.send_message`)

**Step 4: Commit**

```bash
git add README.md
git commit -m "docs: add repo overview and run instructions"
```

### Task 3: Configuration + Credentials

**Files:**
- Create: `docs/configuration.md`

**Step 1: Document required config keys**
List keys read by `load_config` and `setup_services_and_config`, without values. (`main.py:load_config`, `main.py:setup_services_and_config`)

**Step 2: Document Google Sheets credentials**
Note that `client_secret.json` in the repo root is required for Sheets API auth. (`services/google_sheets_service.py:Sheet.setup_service`)

**Step 3: Commit**

```bash
git add docs/configuration.md
git commit -m "docs: add configuration and credentials doc"
```

### Task 4: Outputs + Sheet Layout

**Files:**
- Create: `docs/outputs.md`

**Step 1: Document caches and output artifacts**
Describe cache/output files and their purposes using constants. (`main.py:LAST_UPDATED_FILE`, `main.py:ETR_CACHE_FILE`, `main.py:FLABS_CSV_CACHE`, `services/player_deltas_service.py:ETR_PLAYER_DATA_FILE`, `services/player_deltas_service.py:FLABS_PLAYER_DATA_FILE`, `services/player_deltas_service.py:AVERAGED_PLAYER_DATA_FILE`, `services/implementations/schedule/nba_schedule_service.py:_cache_paths_for`)

**Step 2: Document sheet layout and ranges**
List sheet tabs and ranges from constants. (`services/sheet_config.py:SheetNames`, `services/sheet_config.py:SheetRanges`)

**Step 3: Commit**

```bash
git add docs/outputs.md
git commit -m "docs: add outputs and sheet layout doc"
```

## Acceptance Criteria

- Docs map to entrypoints, pipeline stages, and scheduler behavior with direct code references. (`main.py:main`, `pipeline.py:run_pipeline`, `the_scheduler.py:schedule_tasks`)
- Configuration and credentials are documented without exposing secrets. (`main.py:load_config`, `services/google_sheets_service.py:Sheet.setup_service`)
- Outputs, caches, and sheet ranges are documented using constants. (`main.py:LAST_UPDATED_FILE`, `main.py:ETR_CACHE_FILE`, `main.py:FLABS_CSV_CACHE`, `services/player_deltas_service.py:ETR_PLAYER_DATA_FILE`, `services/player_deltas_service.py:FLABS_PLAYER_DATA_FILE`, `services/player_deltas_service.py:AVERAGED_PLAYER_DATA_FILE`, `services/sheet_config.py:SheetRanges`)
