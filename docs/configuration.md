# Configuration

`config.json` is the primary config source. Environment variables override matching keys.
Both `main.py` and `the_scheduler.py` call `load_dotenv()` at startup, so local `.env`
files are loaded automatically when present.

Resolution precedence is: `env var > config.json > default`.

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
- `notify_lineups` (optional)

When `fetch_flabs_data` is `false`, the app:
- skips FLabs credential resolution and login
- skips FLabs metadata checks and projection fetches
- does not read the FLabs CSV cache
- does not generate `FL DK Points` lineups
- writes `flabs_last_updated` as `null`
- renders `FL disabled` in lineup change notifications

FLabs credentials are not required while `fetch_flabs_data` is `false`.

`config.json.sample` and `.env.example` are provided at repo root.

**Supporting Files**
- `player_aliases.json` maps FantasyLabs names to ETR names when resolving projection mismatches. (`main.py:ALIAS_FILE`, `services/player_name_resolver.py:_load_alias_map`)
- `name_shortcuts.json` provides display-name overrides for compact change notifications. (`services/lineup_comparison_handler.py:_load_name_shortcuts`)

**Google Sheets Credentials**
- Google Sheets access loads service-account credentials from `client_secret.json` in the repository root. (`services/sheets_service.py:build_dfs_sheet_service`)
- The Sheets API scopes include `spreadsheets` and `drive`. (`dfs_common/sheets.py:DEFAULT_SCOPES`)

**Sheet Service Construction**
Use the repo factory to construct the sheet service in one call:

```python
from services.sheets_service import build_dfs_sheet_service

sheet = build_dfs_sheet_service(spreadsheet_id=config["spreadsheet_id"])
```
