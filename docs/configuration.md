# Configuration

`config.json` is the primary config source. Environment variables override matching keys.
`main.py`, `the_scheduler.py` and `snapshot_upload.py` call `load_dotenv()` at startup, so
local `.env` files are loaded automatically when present.

Resolution precedence is: `env var > config.json > default`.

The optional notification settings (`send_notifications`, `notify_lineups`,
`discord_components_v2`, `dashboard_url`, `lineup_notification_delta_threshold`,
`lineup_check_notification_enabled` and the `topn_structure_*` keys)
state their defaults once, as field defaults; `config.py` resolves each key and packs them into
one value that setup and the pipeline pass to the lineup notification run.
(`services/notification_settings.py:NotificationSettings`, `config.py:notification_settings`)
One exception: when `fetch_flabs_data` is `true` (the default), `send_notifications` takes its
default from dfs-common's `resolve_nba_sheet_settings` instead; both defaults are `true`.
(`config.py:load_config`)

**Keep In `.env` (secrets)**
- `ETR_USERNAME`
- `ETR_PASSWORD`
- `FLABS_USERNAME`
- `FLABS_PASSWORD`
- `DISCORD_WEBHOOK`

**Keep In `config.json` (non-secrets)**
- `spreadsheet_id` (required)
- `fetch_flabs_data` (optional, defaults to `true`)
- `send_notifications` (optional, defaults to `true`)
- `discord_components_v2` (optional, defaults to `true`)
- `lineup_check_notification_enabled` (optional, defaults to `true`)
- `dashboard_url` (optional, defaults to empty)
- `lineup_notification_delta_threshold` (optional, defaults to `0.0`, non-negative)
- `top_lineups_count` (optional, defaults to `5`, must be `>=1`)
- `must_have_min_appearances` (optional, defaults to `4`, must be `>=1`)
- `min_lineup_diff` (optional, defaults to `2`, must be between `1` and `7`)
- `notify_lineups` (optional)

`lineup_notification_delta_threshold` controls when changed-player lineup notifications are sent.
- Notify when `abs(new_total - last_notified_total) > threshold`
- Suppress when delta is `<= threshold`
- `0.5` means suppress within `[-0.5, +0.5]`

`discord_components_v2` sends lineup notifications as Discord Components V2 cards, with a
button that opens the NBA dashboard (`dashboard_url`), and Top-N structure notifications as a card too.
When ETR's lineup notification and a Top-N update both send, they go as one message, ETR's card
first. A card Discord rejects is re-sent as the plain text message. Set it to `false` to send plain text only. Environment override:
`DISCORD_COMPONENTS_V2`.

`lineup_check_notification_enabled` sends the Lineup check, one message shortly before a slate's
first game (`docs/lineup-check.md`). Environment override: `LINEUP_CHECK_NOTIFICATION_ENABLED`.

`dashboard_url` is the address the lineup card's "Open Dashboard" button opens, for example
`https://dashboard.example.com/`. When it is unset or blank, the card has no button.
Environment override: `DASHBOARD_URL`.

Environment override is supported via `LINEUP_NOTIFICATION_DELTA_THRESHOLD`.
Environment overrides are also supported via:
- `TOP_LINEUPS_COUNT`
- `MUST_HAVE_MIN_APPEARANCES`
- `MIN_LINEUP_DIFF`

These settings control top-lineup exposure behavior:
- `top_lineups_count` sets how many ETR Top-N lineups are requested for the AdamOpto exposure analysis.
- `must_have_min_appearances` sets the appearance count required for a player to be listed in the `Must-Have` group.
- `min_lineup_diff` sets the minimum lineup-to-lineup player difference enforced while selecting the Top-N set.

When `fetch_flabs_data` is `false`, the app:
- skips FLabs credential resolution and login
- skips FLabs metadata checks and projection fetches
- does not read the FLabs CSV cache
- does not generate `FL DK Points` lineups
- writes `flabs_last_updated` as `null`
- renders `FL disabled` in lineup change notifications

FLabs credentials are not required while `fetch_flabs_data` is `false`.

`config.json.sample` and `.env.example` are provided at repo root.

The DFS Sheet holds only the current slate: each run overwrites it in place, and it keeps no history.

`NBA_SHEET_RUN_RESULTS_FILE` overrides where the pipeline saves the results the snapshot is built from
(absolute, or relative to the repo root). It defaults to `run_results.json` in the repo root, which `.gitignore`
leaves untracked. (`config.py:run_results_path`)

`NBA_SHEET_PROJECTION_HISTORY_DIR` overrides the folder where the pipeline keeps a copy of each ETR NBA projection
update (default `projection_history/` in the repo root, git-ignored). Keep it out of git and out of anything
published. (`docs/outputs.md#projection-history`; `config.py:projection_history_dir_path`)

`NBA_SHEET_BROWSER_SNAPSHOT_FILE` overrides where the uploader writes the browser snapshot it builds from those
results (absolute, or relative to the repo root). It defaults to `browser_snapshot.json` in the repo root, which
`.gitignore` leaves untracked, and the uploader uploads the same file. (`config.py:browser_snapshot_path`)

`NBA_SHEET_NFL_MAIN_SAVED_FILE`, `NBA_SHEET_NFL_MINI_SAVED_FILE` and `NBA_SHEET_NFL_SHOWDOWN_SAVED_FILE` override where the NFL publisher saves each
source's parsed rows (defaults `nfl_main_saved.json`, `nfl_mini_saved.json` and `nfl_showdown_saved.json` in the repo root, git-ignored).
`NBA_SHEET_NFL_MAIN_FILE`, `NBA_SHEET_NFL_MINI_FILE` and `NBA_SHEET_NFL_SHOWDOWN_FILE` override where the uploader builds the dashboard's NFL
files from them (defaults `nfl_main.json`, `nfl_mini.json` and `nfl_showdown.json`). `NBA_SHEET_NFL_SCHEDULE_FILE` overrides where the
uploader caches the nflverse schedule it reads kickoff times from (default `nfl_schedule.csv`). Paths are absolute or relative to the repo root.
(`docs/browser-snapshot.md#nfl-files`; `config.py:nfl_saved_path`, `config.py:nfl_dashboard_path`)

`NBA_SHEET_ETR_STATUS_FILE` overrides where the pipeline writes the ETR status file the uploader publishes (default
`etr_status.json` in the repo root, git-ignored). (`docs/etr-status.md`; `config.py:etr_status_path`)

`NBA_SHEET_REQUEST_UPLOADS` set to `1`, `true`, `yes` or `on` lets a pipeline run start a background upload as soon
as it has something new (`docs/browser-snapshot.md#upload`). It is off by default.
(`services/upload_request.py:request_upload`)

`NBA_SHEET_UPLOAD_LOCK_DIR` overrides where the uploader keeps its two lock files,
`snapshot_upload.running.lock` and `snapshot_upload.waiting.lock` (default: the repo root; absolute, or relative to
it). Every upload of one checkout must use the same folder. (`config.py:upload_lock_dir_path`)

**Snapshot upload (R2)**

`snapshot_upload.py` (`docs/browser-snapshot.md#upload`) reads these from the environment or
`.env` only, never `config.json`. With any of them unset or blank it uploads nothing.
(`services/snapshot_upload.py:R2Settings`)
- `R2_BUCKET`: the bucket holding the snapshot and NFL objects; `nba-sheet-snapshot`, the one the
  dashboard Worker reads (`wrangler.jsonc`)
- `R2_ACCOUNT_ID`: the Cloudflare account ID, which forms the S3 endpoint
- `R2_ACCESS_KEY_ID`
- `R2_SECRET_ACCESS_KEY`

Scope the R2 API token to that one bucket, with Object Read & Write only. The object key is
fixed at `browser_snapshot.json` and is not a setting.

**Supporting Files**
- `player_aliases.json` maps FantasyLabs names to ETR names when resolving projection mismatches. (`main.py:ALIAS_FILE`, `services/player_name_resolver.py:_load_alias_map`)
- `name_shortcuts.json` provides display-name overrides for compact change notifications. (`services/lineup_notification_rendering.py:_load_name_shortcuts`)

**Google Sheets Credentials**
- Google Sheets access loads service-account credentials from `client_secret.json` in the repository root. (`services/sheets_service.py:build_dfs_sheet_service`)
- The Sheets API scopes include `spreadsheets` and `drive`. (`dfs_common/sheets.py:DEFAULT_SCOPES`)
- Every Sheets request retries transient errors (5xx, 429, connection and timeout errors) up to 5 times with exponential backoff, waiting at most 62 s in total, before the run fails. (`services/sheets_service.py:SHEETS_NUM_RETRIES`)

**Sheet Service Construction**
Use the repo factory to construct the sheet service in one call:

```python
from services.sheets_service import build_dfs_sheet_service

sheet = build_dfs_sheet_service(spreadsheet_id=config["spreadsheet_id"])
```
