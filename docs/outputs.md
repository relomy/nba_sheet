# Outputs and Caches

**Cache and Output Files**
- `last_updated.json` stores `etr_last_updated` and `flabs_last_updated` timestamps written by `write_last_updated`, and the locked and ignored players. (`main.py:LAST_UPDATED_FILE`, `services/file_handler.py:write_last_updated`)
- A change to locked or ignored players is **pending** until an ETR lineup has been solved with it. `required_players_signature` and `ignored_players_signature` are what the latest run saw; `etr_constraints_signature` is what the last ETR lineup was solved with. While they differ, the first run with ETR data solves: this run's fetch, or else a readable ETR cache no older than an hour, which needs no ETR request. The cache is solved from for a change only while ETR's update time is today's Eastern date and the last game has not started, and a change that is only pending is not solved from an earlier day's table unless a FantasyLabs update makes that run solve anyway; it waits for today's. Runs that cannot solve it do nothing extra. A solve that finds no lineup is saved as `etr_unsolved_signature`, and the change then waits for new ETR projections, a FantasyLabs update or another change instead of being re-solved each run; if its players differ from those last solved, `etr_constraints_signature` is cleared, so going back to them is solved again. A file without these keys counts what was seen as solved. (`services/run_setup.py:check_update_conditions`, `services/data_fetch.py:fetch_etr_data`)
- `etr_player_data.json` is the ETR projection freshness cache and is loaded/saved via the ETR projection helpers. Player deltas do not read it. (`main.py:ETR_CACHE_FILE`, `services/player_deltas_service.py:save_etr_player_data`, `services/player_deltas_service.py:load_etr_player_data`)
- `flabs_projections.csv` caches the FantasyLabs CSV download. (`main.py:FLABS_CSV_CACHE`, `main.py:fetch_flabs_data`)
- `optimized_lineups.json` stores canonical per-metric notification state with `current_lineup`, `last_notified_lineup`, `last_notified_projections`, `pending_bootstrap_notification`, and `undelivered` fields. `last_notified_projections` is the Player delta baseline: each player's projected points and minutes across the Metric's full projection table, saved when `last_notified_lineup` moves forward. State written before this field existed loads with no baseline, so that Metric's next message's Why line shows only the data age. The notifications entry point reads and writes it through an injected state store; production wires `JsonFileNotificationStateStore` at `config.py:optimized_lineups_path` in `cli/main.py:main`. (`services/player_deltas_service.py:build_projection_snapshot`, `services/player_deltas_service.py:compute_player_deltas`, `services/lineup_handler.py:JsonFileNotificationStateStore`, `services/notifications_pipeline.py:handle_notifications_and_changes`) `undelivered` is set when a Metric's notification failed to send (logged as `NOTIFICATION_FAILURE`): its baseline stays where it was and the next run re-sends it; a missing field reads as false. A failed Top-N send leaves `topn_notification_state.json` unchanged, so the next run decides again. The ETR entry also holds `lineup_check`, what the Lineup check keeps between runs (`docs/lineup-check.md#state`).
- `topn_notification_state.json` stores the Top-N structure notification state: the last sent snapshot and alert time, a pending stabilization, and a deferred cooldown. The notifications entry point reads and writes it through its own injected store, saved after the Metric state of the message that carries it: when ETR's message carries Top-N, right after ETR's Metric state and before FL's and Averaged's; when Top-N is sent alone, after every Metric's state; production wires `JsonFileTopNNotificationStateStore` at `config.py:topn_notification_state_path` (override with `NBA_SHEET_TOPN_NOTIFICATION_STATE_FILE`) in `cli/main.py:main`. (`services/topn_structure_notification_state.py:JsonFileTopNNotificationStateStore`, `services/notifications_pipeline.py:handle_notifications_and_changes`)
- `etr_sign_ins.json` counts today's ETR sign-in attempts per sport (the US Eastern date). A sign-in is one submission of the credentials, by requests or by the browser, from the updater or `check_etr` (`--sign-in` or `--rendered-html`). The limits are 50 for NBA (and `check_etr`) and 15 for NFL, a backstop against runaway sign-ins that normal days do not reach; neither can use the other's share. At the limit no credentials are sent, a saved session is still used, and no cooldown starts. A count that cannot be read or saved stops sign-ins (an unreadable one for the rest of the day). Delete the file to reset it. Override the path with `NBA_SHEET_ETR_SIGN_INS_FILE`. (`config.py:etr_sign_ins_path`, `services/etr_sign_ins.py`)
- `etr_cooldown.json` stores the ETR cooldown: version, failure count, last failure category, last attempt time and do-not-contact-before time (UTC), the pre-tip marker (`pre_tip_attempt_slate`, `pre_tip_attempt_failed`) and the alert markers (`alerted`, `stale_alerted_slate`, `failing_alerted_slate`) and `browser_delivered` (the last outcome was a browser delivery; the alerts treat it as a recovery until the next success or failure), with no cookies or credentials. While the cooldown is active every ETR network call (requests login, requests fetch and browser fallback) is skipped and the previous ETR cache is kept, even with `--force-update`. A failed requests login starts or extends it even when the browser fallback then succeeds; only a requests-path success clears it. Files written before #218 may still carry `login_failure_count` and `login_do_not_contact_before`; they are ignored. Delete this file to reset the cooldown, for example after clearing the ETR account flag. A missing, empty, corrupt or unknown-version file counts as no history; an invalid field loses only itself. Override the path with `NBA_SHEET_ETR_COOLDOWN_FILE`. (`config.py:etr_cooldown_path`, `services/etr_cooldown.py:EtrCooldown`, `services/run_setup.py:_fetch_etr_update`)
- `etr_status.json` records each ETR check for the dashboard (`docs/etr-status.md`): replaced atomically under `etr_status.lock` on each pipeline run, git-ignored, and uploaded to the R2 object of the same name. Override the path with `NBA_SHEET_ETR_STATUS_FILE`. (`config.py:etr_status_path`, `services/etr_status.py`)
- `run_results.json` is the pipeline's saved results (ETR table, ETR Opto, whole Top-N analysis, ETR update time and fallback flag, team tipoffs, run start time), replaced atomically after the last-updated write on each run that proceeds; a failed save is logged as `RUN_RESULTS_SAVE_FAILED` and stops nothing. It is git-ignored; override the path with `NBA_SHEET_RUN_RESULTS_FILE`. (`config.py:run_results_path`, `services/run_results.py`, `pipeline.py:run_pipeline`)
- `nfl_main_saved.json`, `nfl_mini_saved.json` and `nfl_showdown_saved.json` are the NFL publisher's saved rows, one per source: every field ETR sent for the DraftKings rows plus the source's time (ETR's for Main, the fetch time for Showdown), replaced atomically after a worksheet write, or when the file doesn't exist yet. A skipped fetch or an invalid dataset leaves them as they are; a failed save is logged as `NFL_SAVE_FAILED`, stops nothing and removes the stale file so the next fetch saves again. They are git-ignored; override the paths with `NBA_SHEET_NFL_MAIN_SAVED_FILE`, `NBA_SHEET_NFL_MINI_SAVED_FILE` and `NBA_SHEET_NFL_SHOWDOWN_SAVED_FILE`. Mini has no worksheet: its file is replaced after every readable fetch, and a failed Mini save raises (the old file stays) instead of being logged. (`config.py:nfl_saved_path`, `services/nfl_saved.py`)
- NFL fetch times, US Eastern, September to February 15, one attempt per window. Main: Tue–Fri 10:00; Sat 10:00, 12:00, 15:00; Sun 08:00, 09:00, 12:00, 12:45, 15:45. Showdown: Mon–Sat 11:00, 14:00, 17:00, 19:30, 20:00; Sun 17:00, 19:30, 20:00. Mini (one page, the Early Only, Afternoon Only and Saturday slates): Sat 15:30; Sun 12:20, 15:25. A Main or Showdown window that a hold or a lock delays stays open until the next Main or Showdown window starts that day (the day's last closes 15 minutes after its start), and the first run that may contact ETR takes it; a run 5 or more minutes late logs how late. Main wins a shared start time. A Mini window overlaps those without closing them and stays open until the next window of any source starts. It has its own attempt record, so one run attempts one window, the earliest-started one not yet attempted. (`services/etr_nfl.py`, `services/etr_nfl_windows.py`)
- `nfl_main.json`, `nfl_mini.json` and `nfl_showdown.json` are the dashboard's NFL files (`docs/browser-snapshot.md#nfl-files`), built by `snapshot_upload.py` from those saved rows on each uploader run, replaced atomically, and uploaded to the R2 objects of the same names. Override the paths with `NBA_SHEET_NFL_MAIN_FILE`, `NBA_SHEET_NFL_MINI_FILE` and `NBA_SHEET_NFL_SHOWDOWN_FILE`. `nfl_schedule.csv` is the uploader's cached copy of the nflverse schedule, used for kickoff times (`docs/browser-snapshot.md#nfl-files`); it is git-ignored. (`config.py:nfl_schedule_cache_path`) (`config.py:nfl_dashboard_path`, `services/nfl_dashboard.py:rebuild_nfl_file`)
- `browser_snapshot.json` is the latest browser snapshot (`docs/browser-snapshot.md`), built by `snapshot_upload.py` from `run_results.json` on each uploader run and replaced atomically; the pipeline no longer writes it. It keeps no history and stays the last good build: a skipped or failed build leaves the previous file in place, and that file is uploaded to the R2 object `browser_snapshot.json` (`docs/browser-snapshot.md#upload`). Override the local path with `NBA_SHEET_BROWSER_SNAPSHOT_FILE`. (`config.py:browser_snapshot_path`, `services/browser_snapshot_writer.py:rebuild_browser_snapshot`, `cli/snapshot_upload.py:run_cli`)
- `unmatched_players.json` stores unmatched FantasyLabs players with candidate matches when name resolution fails. (`main.py:UNMATCHED_FILE`, `services/player_name_resolver.py:_write_unmatched`)
- `cookies_etr.pkl` and `cookies_flabs.pkl` store session cookies for ETR and FantasyLabs logins. `check_etr` reads a copy of `cookies_etr.pkl` and writes the file only after a successful `--sign-in`. (`services/implementations/etr_service.py:COOKIE_FILE`, `services/implementations/flabs_service.py:COOKIE_FILE`, `services/cookie_session_service.py:save_cookies`)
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

## Success marker

`logs/main.last-success`, under the checkout, is an empty file. Its modification time is when the lineup run (`main.py`)
last finished without an error; a health check reads nothing else. A run with nothing to do, or that skipped the ETR
fetch on purpose (a cooldown, for example), counts. git ignores it with the rest of `logs/`, so a log rotation rule
must not match it. `NBA_SHEET_LOG_DIR` does not move it; `NBA_SHEET_LAST_SUCCESS_FILE` overrides the path.
(`config.py:last_success_path`, `cli/main.py:run_cli`)

A run that ends on an error leaves the file as it was: anything logged as `Unhandled error in main.`, such as a
config, Sheets or optimizer exception or a failure to save notification state outside the Lineup check, and a run that
is killed. A marker that
cannot be written is logged as `SUCCESS_MARKER_WRITE_FAILED` and changes nothing else.

It proves the run got to the end, not that every part of it worked. Errors the run handles and carries on from do not
block it, for example:

- an ETR or FantasyLabs sign-in or fetch failure, including one that repeats every run (ETR alerts report ETR's);
- ETR cooldown state that cannot be saved, which also skips the ETR fetch;
- a solve that finds no lineup, or a late-swap rebalance that fails (the lineup is kept as it was);
- a Discord send that fails (`NOTIFICATION_FAILURE notification=...`; the next run that solves again re-sends it);
- a failed Lineup check, including its own save of notification state, or a run lock it cannot take;
- a failure of the NFL step, the ETR status file, the saved run results, the projection history copy or the upload
  request.

So it says nothing about whether ETR data is fresh or the dashboard is current.

## Projection history

`projection_history/` keeps one gzipped JSON file per distinct ETR NBA projection update, with the ETR Opto built
from it, so late projection changes can be compared with results later. Nothing deletes these files or reads them
back. This is ETR's paid data and the repo is public: the folder is git-ignored and nothing uploads it. Override it
with `NBA_SHEET_PROJECTION_HISTORY_DIR`. (`services/projection_history.py`, `pipeline.py:_save_projection_copy`)

Files are named `<ETR update time, UTC>_<content hash>.json.gz`, for example `20261204T190500Z_0a1b2c3d4e5f.json.gz`.
The time reads `unknown` when ETR's page gave none. To read one: `gzip -dc <file> | python3 -m json.tool`.

| Field | Meaning |
| --- | --- |
| `version` | Format version, 1. |
| `slate` | `name` (`NBA Main`), `date` (US Eastern day of the first game) and `firstTipoff`; the last two are null when no game start was known. |
| `etrUpdatedAt` | ETR's update time, or null when its page gave none. |
| `fetchedAt` | When we fetched it: the start of the pipeline run, just before it contacts ETR. |
| `players` | Every player with a salary: `id`, `name`, `team`, `positions`, `salary`, `projection`, `minutes`, `ownership` (left out when ETR gave none) and `tipoff` (left out when unknown), with the meanings in `docs/browser-snapshot.md#pipeline-mapping`. |
| `lineup` | The ETR Opto after late swap: `picks` (`slot`, `playerId`, `name`), total `points` and `salary`. Null when no lineup was possible. |
| `requiredPlayers`, `ignoredPlayers` | The Sheet's constraints the lineup was built under. |

Times are UTC. A copy is saved after the run's notifications, saved results and upload request, by runs that took
their table from their own ETR fetch, including after the first game starts. The same ETR time with the same
players is not saved again, so a later run that only changed the constraints or FLabs adds no copy, and the file
keeps the first lineup. A failed save is logged as `PROJECTION_COPY_SAVE_FAILED` and stops nothing. A process killed
mid-write can leave a `.tmp` file, which is safe to delete.
