# Outputs and Caches

**Cache and Output Files**
- `last_updated.json` stores `etr_last_updated` and `flabs_last_updated` timestamps written by `write_last_updated`. (`main.py:LAST_UPDATED_FILE`, `services/file_handler.py:write_last_updated`)
- `etr_player_data.json` is used for ETR projection caching and is loaded/saved via the ETR projection helpers. (`main.py:ETR_CACHE_FILE`, `services/player_deltas_service.py:save_etr_player_data`, `services/player_deltas_service.py:load_etr_player_data`)
- `flabs_projections.csv` caches the FantasyLabs CSV download. (`main.py:FLABS_CSV_CACHE`, `main.py:fetch_flabs_data`)
- `flabs_player_data.json` stores FLabs projection snapshots for deltas. (`services/player_deltas_service.py:FLABS_PLAYER_DATA_FILE`, `services/player_deltas_service.py:save_projection_data`)
- `averaged_player_data.json` stores averaged projection snapshots for deltas. (`services/player_deltas_service.py:AVERAGED_PLAYER_DATA_FILE`, `services/player_deltas_service.py:save_projection_data`)
- Schedule caches are stored at `sources/schedule_cache/<YYYY-MM-DD>.json`. (`services/implementations/schedule/nba_schedule_service.py:_cache_paths_for`, `services/implementations/schedule/nba_schedule_service.py:get_team_schedule`)

**Sheets and Ranges**
- Sheet tabs are named `AdamOpto`, `ETR Projections`, `FLabs Projections`, and `Combined Projections`. (`services/sheet_config.py:SheetNames`)
- The `AdamOpto` sheet is cleared/written over range `A1:J999` when writing optimized lineups. (`services/sheet_config.py:SheetRanges.ADAM_OPTO_FULL`, `main.py:write_optimized_lineups_to_sheet`)
- Optimized lineups are written starting at `A3` on `AdamOpto`. (`services/sheet_config.py:SheetRanges.ADAM_OPTO_LINEUPS_START`, `main.py:write_final_outputs`)
- ETR projections are written to `A3:K999` on `ETR Projections`. (`services/sheet_config.py:SheetRanges.ETR_PROJECTIONS_BODY`, `main.py:write_etr_sheet`)
- FLabs projections are written to `A3:I999` on `FLabs Projections`. (`services/sheet_config.py:SheetRanges.FLABS_PROJECTIONS_BODY`, `main.py:write_flabs_sheet`)
- Combined projections are written to `A3:M999` on `Combined Projections`. (`services/sheet_config.py:SheetRanges.COMBINED_PROJECTIONS_BODY`, `main.py:write_combined_sheet`)
- Ignored players are read from `I4:I12`, written starting at `I14`, and cleared starting at `I15` for 10 rows. (`services/sheet_config.py:SheetRanges.IGNORED_READ_RANGE`, `services/sheet_config.py:SheetRanges.IGNORED_WRITE_START`, `services/sheet_config.py:SheetRanges.IGNORED_CLEAR_START`, `services/sheet_config.py:SheetRanges.PLAYER_LIST_ROWS`, `services/implementations/dfs_dk_sheet.py:DfsDkSheet.get_ignored_players`, `services/implementations/dfs_dk_sheet.py:DfsDkSheet.write_ignored_players`)
- Required players are read from `J4:J12`, written starting at `J14`, and cleared starting at `J15` for 10 rows. (`services/sheet_config.py:SheetRanges.REQUIRED_READ_RANGE`, `services/sheet_config.py:SheetRanges.REQUIRED_WRITE_START`, `services/sheet_config.py:SheetRanges.REQUIRED_CLEAR_START`, `services/sheet_config.py:SheetRanges.PLAYER_LIST_ROWS`, `services/implementations/dfs_dk_sheet.py:DfsDkSheet.get_required_players`, `services/implementations/dfs_dk_sheet.py:DfsDkSheet.write_required_players`)
- The last-updated timestamp is written to cell `A1`. (`services/sheet_config.py:SheetRanges.LAST_UPDATED_CELL`, `services/google_sheets_service.py:Sheet.add_last_updated_timestamp`)
