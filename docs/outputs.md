# Outputs and Caches

**Cache and Output Files**
- `last_updated.json` stores `etr_last_updated` and `flabs_last_updated` timestamps written by `write_last_updated`. (`main.py:LAST_UPDATED_FILE`, `services/file_handler.py:write_last_updated`)
- `etr_player_data.json` is the ETR projection freshness cache and is loaded/saved via the ETR projection helpers. Player deltas do not read it. (`main.py:ETR_CACHE_FILE`, `services/player_deltas_service.py:save_etr_player_data`, `services/player_deltas_service.py:load_etr_player_data`)
- `flabs_projections.csv` caches the FantasyLabs CSV download. (`main.py:FLABS_CSV_CACHE`, `main.py:fetch_flabs_data`)
- `optimized_lineups.json` stores canonical per-metric notification state with `current_lineup`, `last_notified_lineup`, `last_notified_projections`, and `pending_bootstrap_notification` fields. `last_notified_projections` is the Player delta baseline: each player's projected points and minutes across the Metric's full projection table, saved when `last_notified_lineup` moves forward. State written before this field existed loads with no baseline, so that Metric's next message shows blank Player deltas. (`services/player_deltas_service.py:build_projection_snapshot`, `services/player_deltas_service.py:compute_player_deltas`, `services/lineup_handler.py:LINEUP_FILE`, `services/lineup_handler.py:load_notification_state`, `services/lineup_handler.py:save_notification_state`)
- `unmatched_players.json` stores unmatched FantasyLabs players with candidate matches when name resolution fails. (`main.py:UNMATCHED_FILE`, `services/player_name_resolver.py:_write_unmatched`)
- `cookies_etr.pkl` and `cookies_flabs.pkl` store session cookies for ETR and FantasyLabs logins. (`services/implementations/etr_service.py:COOKIE_FILE`, `services/implementations/flabs_service.py:COOKIE_FILE`, `services/cookie_session_service.py:save_cookies`)
- Daily logs are written under `logs/` with date-based filenames. (`services/logging_config.py:setup_logging`)
- Schedule caches are stored at `sources/schedule_cache/<YYYY-MM-DD>.json`. (`services/implementations/schedule/nba_schedule_service.py:_cache_paths_for`, `services/implementations/schedule/nba_schedule_service.py:get_team_schedule`)

**Supporting Input Files**
- `player_aliases.json` maps FantasyLabs names to ETR names during FLabs matching. (`main.py:ALIAS_FILE`, `services/player_name_resolver.py:_load_alias_map`)
- `name_shortcuts.json` provides display-name overrides for compact notifications. (`services/lineup_notification_rendering.py:_load_name_shortcuts`)

**Sheets and Ranges**
- Sheet tabs are named `AdamOpto`, `ETR Projections`, `FLabs Projections`, and `Combined Projections`. (`services/sheet_config.py:SheetNames`)
- `write_final_outputs` clears `A3:H999` on `AdamOpto` before writing the final lineup block plus any appended ETR Top-N analysis rows starting at `A3`. (`services/final_outputs.py:write_final_outputs`, `services/sheet_config.py:SheetRanges.ADAM_OPTO_OUTPUT_CLEAR`, `services/sheet_config.py:SheetRanges.ADAM_OPTO_LINEUPS_START`, `services/dfs_sheet_domain.py:build_lineup_values`)
- When the optimizer finds fewer lineups than requested, the appended ETR Top-N analysis includes a warning row noting the partial result. (`services/lineup_pipeline.py:_build_etr_topn_analysis`, `services/dfs_sheet_domain.py:_build_etr_topn_analysis_values`)
- ETR projections are written to `A3:K999` on `ETR Projections`. (`services/sheet_config.py:SheetRanges.ETR_PROJECTIONS_BODY`, `main.py:write_etr_sheet`)
- FLabs projections are written to `A3:I999` on `FLabs Projections`. (`services/sheet_config.py:SheetRanges.FLABS_PROJECTIONS_BODY`, `main.py:write_flabs_sheet`)
- Combined projections are written to `A3:M999` on `Combined Projections`. (`services/sheet_config.py:SheetRanges.COMBINED_PROJECTIONS_BODY`, `main.py:write_combined_sheet`)
- Ignored players are read from `I4:I12`, written starting at `I14`, and cleared starting at `I15` for 10 rows. (`services/sheet_config.py:SheetRanges.IGNORED_READ_RANGE`, `services/sheet_config.py:SheetRanges.IGNORED_WRITE_START`, `services/sheet_config.py:SheetRanges.IGNORED_CLEAR_START`, `services/sheet_config.py:SheetRanges.PLAYER_LIST_ROWS`, `services/dfs_sheet_service.py:DfsSheetService.get_ignored_players`, `services/dfs_sheet_service.py:DfsSheetService.write_ignored_players`)
- Required players are read from `J4:J12`, written starting at `J14`, and cleared starting at `J15` for 10 rows. (`services/sheet_config.py:SheetRanges.REQUIRED_READ_RANGE`, `services/sheet_config.py:SheetRanges.REQUIRED_WRITE_START`, `services/sheet_config.py:SheetRanges.REQUIRED_CLEAR_START`, `services/sheet_config.py:SheetRanges.PLAYER_LIST_ROWS`, `services/dfs_sheet_service.py:DfsSheetService.get_required_players`, `services/dfs_sheet_service.py:DfsSheetService.write_required_players`)
- The last-updated timestamp is written to cell `A1`. (`services/sheet_config.py:SheetRanges.LAST_UPDATED_CELL`, `services/dfs_sheet_service.py:DfsSheetService.add_last_updated_timestamp`)
