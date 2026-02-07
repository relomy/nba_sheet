# Configuration

The application loads `config.json` from the repository root. (`main.py:load_config`)

**Required Keys**
- `etr_username` and `etr_password` are used to authenticate the ETR service. (`main.py:setup_services_and_config`)
- `flabs_username` and `flabs_password` are used to authenticate the FantasyLabs service. (`main.py:setup_services_and_config`)
- `spreadsheet_id` is used to target the Google Sheet for reads and writes. (`main.py:setup_services_and_config`)
- `discord_webhook` is used to initialize the Discord webhook client. (`main.py:setup_services_and_config`)

**Optional Keys**
- `send_notifications` defaults to `True` when omitted. (`main.py:setup_services_and_config`)
- `notify_lineups` defaults to the per-metric mapping defined in `setup_services_and_config` when omitted. (`main.py:setup_services_and_config`)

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
