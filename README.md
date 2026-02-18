# nba_sheet

This repository contains a pipeline that fetches ETR and FantasyLabs projections, writes projections to Google Sheets, optimizes DraftKings lineups, and optionally sends Discord notifications.

## Tooling

- Setup: `uv sync`
- Format: `uv run ruff format .`
- Lint: `uv run ruff check .`
- Types: `uv run ty check`
- Tests: `uv run pytest`

## Shared Infrastructure
- Google Sheets + Discord primitives are provided by `dfs_common`.
- Local development expects `dfs_common` as a sibling directory (see `pyproject.toml:[tool.uv.sources]`).

## Config Model
- `config.json` is the primary source for non-secret settings.
- Environment variables override matching keys.
- Secrets should live in `.env` (`ETR_USERNAME`, `ETR_PASSWORD`, `FLABS_USERNAME`, `FLABS_PASSWORD`, `DISCORD_WEBHOOK`).
- Sample files are provided: `.env.example`, `config.json.sample`.

Google Sheets helpers look for `client_secret.json` at the repo root. `dfs_common.sheets`
will exit with a clear `FileNotFoundError` if it cannot find the file, so place the service
account key in the repository root before running the sheet writer services.

## Entry Points
- Cron-safe wrapper: `main.py` (delegates to `src/nba_sheet/cli/main.py`).
- Scheduler wrapper: `the_scheduler.py` (delegates to `src/nba_sheet/cli/the_scheduler.py`).
- Internal CLI package lives under `src/nba_sheet/cli/`.

## Pipeline Flow
- The pipeline sets up services/config, checks update conditions, fetches ETR/FLabs data, enriches with schedule info, writes projection sheets, computes combined projections, optimizes lineups, handles notifications, writes final outputs, and records last-updated timestamps. (`pipeline.py:run_pipeline`)
- The pipeline stops early if `check_update_conditions()` returns `False`. (`pipeline.py:run_pipeline`, `main.py:check_update_conditions`)
- Combined projections are only written when both ETR data and FLabs data are available. (`pipeline.py:run_pipeline`)

## Notifications
- Notification delivery is controlled by `send_notifications` and the per-metric `notify_lineups` configuration. (`main.py:setup_services_and_config`, `main.py:handle_notifications_and_changes`)
- Discord messages are chunked to fit size limits, and rate-limited responses are retried once after sleeping. (`dfs_common/discord.py:WebhookSender._chunk_message`, `dfs_common/discord.py:WebhookSender.send_message`)
