# nba_sheet

`nba_sheet` is a Python pipeline for DraftKings NBA workflows. It pulls ETR (and optionally
FantasyLabs) projections, writes sheet outputs, optimizes lineups, and posts Discord updates
for lineup and exposure changes.

## Features

- End-to-end projection pipeline with optional FLabs integration.
- Top-N lineup optimization with diversity constraints (`top_lineups_count`, `min_lineup_diff`).
- ETR Top-N exposure analysis written to the AdamOpto output area.
- Configurable notification thresholding via `lineup_notification_delta_threshold`.
- Per-metric notification toggles via `notify_lineups`.
- Optional scheduler entrypoint for recurring runs.

## Installation

1. Use Python `>=3.11,<3.12`.
2. `dfs-common` installs automatically as a git dependency (`relomy/dfs-common`,
   tracking `main`) — GitHub read access is required, no sibling checkout.
3. Install dependencies:

```bash
uv sync
```

On macOS arm64, install native CBC and make sure it is on the `PATH` used by
the application:

```bash
brew install cbc
command -v cbc
cbc -stop
```

Then verify optimization with a real solve using the optimizer tests:

```bash
uv run pytest tests/test_optimizer.py
```

Other platforms continue to use PuLP's bundled CBC.

## Usage

Run one pipeline cycle:

```bash
uv run python main.py
```

Force a run even if timestamps appear unchanged:

```bash
uv run python main.py --force-update
```

Run the scheduler loop:

```bash
uv run python the_scheduler.py
```

## Configuration

- Copy `config.json.sample` to `config.json` for non-secret settings.
- Copy `.env.example` to `.env` for secrets:
  `ETR_USERNAME`, `ETR_PASSWORD`, `FLABS_USERNAME`, `FLABS_PASSWORD`, `DISCORD_WEBHOOK`.
- Environment variables override matching `config.json` keys.
- Place `client_secret.json` in the repository root for Google Sheets service-account access.

Common lineup/notification controls:
- `fetch_flabs_data`
- `send_notifications`
- `discord_components_v2`
- `lineup_notification_delta_threshold`
- `top_lineups_count`
- `must_have_min_appearances`
- `min_lineup_diff`
- `notify_lineups`

## Tooling

- Setup: `uv sync`
- Tests: `uv run pytest`
- Format check: `uv run --group quality ruff format --check --exclude .ci .`
- Lint: `uv run --group quality ruff check`
- Types: `uv run --group quality ty check`
- Complexity floor: `uv run --group quality xenon --max-absolute C src`
- Complexity ratchet: `uv run --group quality complexity-ratchet --base origin/main --worktree`

## API Reference

- CLI wrappers: `main.py`, `the_scheduler.py`
- CLI implementation: `src/nba_sheet/cli/`
- Pipeline entrypoint: `src/nba_sheet/pipeline.py`
- Service modules: `src/nba_sheet/services/`

## Additional Docs

- [Configuration](docs/configuration.md)
- [Outputs and Caches](docs/outputs.md)
- [Changelog](CHANGELOG.md)

## Contributing

Before opening a PR, run:

```bash
uv run pytest
uv run --group quality xenon --max-absolute C src
uv run --group quality ruff format --check --exclude .ci .
uv run --group quality ruff check
uv run --group quality ty check
```

## License

No license file is currently present in this repository.
