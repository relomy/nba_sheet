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

1. Use Python `>=3.13,<3.14`.
2. `dfs-common` installs automatically as a git dependency (`relomy/dfs-common`,
   pinned to a release tag) — no GitHub credentials or sibling checkout needed.
3. Install dependencies:

```bash
uv sync
```

Run `scripts/post-sync.sh` after every `uv sync` on a deploy host. It installs the
Playwright Chromium that ETR's browser login needs, which `uv sync` does not update.

The optimizer solves with HiGHS through PuLP 4 (`pulp[highs]`, backed by the
`highspy` wheel), so no native solver install is needed. Verify optimization
with a real solve using the optimizer tests:

```bash
uv run pytest tests/test_optimizer.py
```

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

Upload the latest browser snapshot to R2 (its own cron job; see
[Upload](docs/browser-snapshot.md#upload)):

```bash
uv run python snapshot_upload.py
```

First-time setup of Cloudflare Access, R2 and the uploader cron line:
`scripts/setup-dashboard-real-data.sh` (see
[Deploy](docs/deploy-dashboard.md#access)).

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
- `dashboard_url`
- `lineup_notification_delta_threshold`
- `lineup_check_notification_enabled`
- `top_lineups_count`
- `must_have_min_appearances`
- `min_lineup_diff`
- `notify_lineups`

## Tooling

- Setup: `uv sync`
- Tests: `uv run pytest`
- Quality (format, lint, types, complexity): `scripts/check-quality.sh`; see `docs/TESTING.md`

## API Reference

- CLI wrappers: `main.py`, `the_scheduler.py`, `snapshot_upload.py`
- CLI implementation: `src/nba_sheet/cli/`
- Pipeline entrypoint: `src/nba_sheet/pipeline.py`
- Service modules: `src/nba_sheet/services/`

## Additional Docs

- [Configuration](docs/configuration.md)
- [Outputs and Caches](docs/outputs.md)
- [Lineup check](docs/lineup-check.md)
- [Changelog](CHANGELOG.md)

## Contributing

Before opening a PR, run the completion checks in `docs/TESTING.md`.

## License

No license file is currently present in this repository.

## Data attribution

NFL kickoff times come from the [nflverse](https://github.com/nflverse/nflverse-data) schedule data, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
