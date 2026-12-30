# Browser snapshot contract

The browser shows one complete saved slate snapshot as JSON. It fetches the
published one from `/api/snapshot` (`docs/deploy-dashboard.md`). Until that
request ends, the page shows its title (with the tabs, below 1100 px) and, after 300 ms, "Loading the
latest lineup…"; there is no lineup, player list, Copy, Import or change bar. A
loaded snapshot opens with its saved edits on the chosen opening tab. If none is
published (404), or the request or validation fails, the page says which and
offers Import snapshot and Show example data, plus Try again after a failure. The
example appears only when asked for, except on the local dev server, which shows
it when nothing is published. A snapshot can also be
imported from a local file. Both go through the same validation. The dashboard
keeps the recommendation immutable and uses the matching pool for personal
optimizer work (see [NBA pages](#nba-pages)).

## Required shape

```json
{
  "schemaVersion": 1,
  "snapshotId": "stable-id-from-the-exporter",
  "slate": {
    "name": "NBA Main",
    "date": "2026-10-28T23:00:00Z",
    "site": "DraftKings",
    "contestType": "Classic",
    "salaryCap": 50000
  },
  "source": { "name": "ETR / Averaged", "updatedAt": "2026-10-28T18:10:00Z" },
  "capturedAt": "2026-10-28T18:12:00Z",
  "metric": "Averaged DK Points",
  "players": [
    { "id": "stable-player-id", "name": "Player Name", "team": "BOS", "positions": ["SG", "SF"], "salary": 6500, "projection": 32.6, "minutes": 34, "ownership": 12.5 }
  ],
  "recommendation": {
    "picks": [{ "playerId": "stable-player-id", "slot": "SG" }],
    "points": 32.6,
    "salary": 6500
  },
  "topLineups": { "count": 5, "appearances": { "stable-player-id": 4 } }
}
```

The abbreviated example above is not importable: a real recommendation needs
all eight slots and a sufficiently complete pool. Import validation checks
unique player IDs, finite values, known eligibility, one player per slot,
slot eligibility, positive recommendation projections, exact salary and point
totals, and the configured cap. The recommendation references IDs in the same
snapshot pool so later slate updates cannot silently change its players.

`topLineups` is optional: `count` is the number of ETR Top-N lineups the pipeline found (not the number it was
asked for), and `appearances` maps a player ID to how many of them include that player. The browser shows the
chip `4/5` beside such a player, and none for players who are absent. It rejects a `count` that is not a whole
number of at least 1, a player ID not in the pool, and an appearance count that is negative, fractional or above
`count`. Snapshots without it still load and show no chips, so `schemaVersion` stays 1. The Core, Must-Have and
Strong Pool groups are not stored: they follow from the counts. The lineups follow the Sheet's required and
ignored players and do not change with edits made in the browser.

`snapshotId` is stable for the slate/export family. `source.updatedAt` is the
actual source timestamp, and `capturedAt` is the actual export time. Do not
invent either value. The browser currently labels source age over six hours as
aging and over 24 hours as stale; those labels do not validate injury news or
guarantee source completeness. If sources have different update times, the
exporter should identify the metric's relevant source and timestamp rather
than presenting one blended freshness value.

## Personal browser state

Locks, exclusions, and projection overrides are saved in local storage under a
key derived from `snapshotId`, `source.updatedAt`, and `capturedAt`. A new
snapshot version starts clean, while returning to the same version restores
those personal edits. The saved state does not contain source player records,
credentials, or a replacement recommendation. Clearing browser storage clears
personal edits.

The included `web/fixtures/synthetic-example-snapshot.json` exists only to
exercise rendering and comparison. Its source name says Synthetic fixture,
its ID is synthetic, the UI brands it as example data, and its timestamp is a
sentinel that the UI never presents as freshness. It is not a saved pipeline
result.

## Pipeline mapping

Each pipeline run that proceeds past the update check saves its results to
`run_results.json` (see `docs/outputs.md`), after the last-updated write. The
uploader builds the snapshot from that file, in one place only, and writes
`browser_snapshot.json` (`services/browser_snapshot_writer.py:rebuild_browser_snapshot`).
It is built from the run's saved ETR table and ETR Opto, never read back
from the Sheet, by `services/browser_snapshot.py:build_browser_snapshot`. The
pipeline does not write the snapshot; [Upload](#upload) publishes it.

| Field | Source |
| --- | --- |
| `players[].name`, `team`, `salary`, `projection`, `minutes` | The ETR table as written to the ETR Projections tab. ETR's `slateName` field holds the player's name; `slateId` holds a per-player ID, despite their misleading names. Rows with salary 0 are left out, as the Sheet does. Minutes are emitted as ETR sends them (0 in the 2026-12-04 probe). |
| `players[].ownership` | Optional. ETR's projected DraftKings ownership (`DK Own`) in percentage points, for example `57.8`; 0 is kept as 0. Left out when ETR gave no value (the normalizer marks that with `DK Own Missing`, since it turns the value into 0) or the value is not a number from 0 to 100. The browser accepts snapshots with or without it, and rejects a present value outside 0 to 100. Points per $1K is not stored: the browser calculates it from the projection it shows. |
| `players[].positions` | ETR's eligibility position, else the DK position, split on `/`: the lineup code's rule. |
| `players[].id` | ETR's numeric `slateId` per-player ID on DK rows (`site` is `DK` or `DraftKings`); otherwise a key derived from the normalized name plus team. Non-numeric `slateId` values use the derived ID. Duplicate IDs skip the snapshot. |
| `idScheme` | Optional, ignored by the browser: `"source"` when any numeric ETR `slateId` is used, otherwise `"derived"`. Individual rows without a usable source ID still use derived IDs. |
| `topLineups` | Optional. The saved Top-N analysis: `found_count` and each exposure's `appearances`, matched to pool players by name. Exposures for players outside the pool are dropped. Left out, with `BROWSER_SNAPSHOT_TOP_LINEUPS_SKIPPED reason=invalid_analysis` logged when the analysis is malformed, and silently when there is none or it found no lineups; it never skips the snapshot. |
| `recommendation` | The ETR Opto lineup after late swap: picks with their filled slot (PG, SG, SF, PF, C, G, F, UTIL), total points and salary. |
| `source` | `"ETR"` and ETR's update time in UTC. |
| `capturedAt` | The pipeline run's start time (its injected clock) in UTC, saved with the results. A rebuild keeps it, so it never makes data look fresher. |
| `metric` | `"ETR DK Points"`. |
| `slate` | `"NBA Main"`, `"DraftKings"`, `"Classic"`, the shared salary cap, and the earliest tipoff among the pool's teams as the date. |
| `snapshotId` | `draftkings-classic-nba-main-<Eastern slate date>`, stable per slate family. |

In the observed ETR data, `slateName` contains the player name. The pipeline's
MAIN-slate filter uses `Slate` when present and falls back to `slateName` when
it is absent.

The recommendation reflects the Sheet's required and ignored players while the
pool lists everyone, so a browser re-solve can differ from it.

**Saved results.** `run_results.json` (format `version` 1) holds the full ETR table, the ETR Opto, the whole
Top-N analysis (used for `topLineups`), ETR's update time and whether it is a fallback, the team tipoffs and the
run's start time. Times are timezone-aware and round-trip exactly; missing ownership stays `null`, not 0. The
pipeline replaces it atomically, so the uploader never reads a half-written file. A save failure logs
`RUN_RESULTS_SAVE_FAILED` and changes nothing else in the run. An older version that can be read still loads, with
absent fields unknown (a missing fallback flag counts as a fallback); a newer or unreadable file is skipped.
(`services/run_results.py`)

**Skips.** No file is written, and any previous file stays in place, when there
is no ETR Opto, no ETR update time, fewer than eight pool players, no tipoffs,
a duplicate player ID, or a failed self-check of the parser's invariants. Each
uploader run logs one outcome: `BROWSER_SNAPSHOT_WRITTEN`,
`BROWSER_SNAPSHOT_SKIPPED reason=<reason>` (also `run_results_missing` and `run_results_unreadable`), or
`BROWSER_SNAPSHOT_FAILED` with the traceback. `browser_snapshot.json` stays the last good build and is what gets
uploaded when there is nothing to build from, or the build is skipped or fails; an unexpected build error also
makes the command exit nonzero, after the upload.

## NFL files

The NBA snapshot above needs an eight-slot lineup, so ETR's DraftKings NFL projections travel in three separate files,
one per source, each in its own version-1 format. Main, Mini (the Early Only, Afternoon Only and Saturday slates) and
Showdown are fetched at different times, so none overwrites or waits for the other, and a missing or broken one never
changes the others. There is no NFL recommendation: the dashboard solves each NFL lineup in the browser from these files (`web/src/contests.ts`).

**Saved rows.** After a worksheet write (or, when the write is skipped, only if the file doesn't exist yet), the NFL
publisher saves that source's DraftKings rows to a local git-ignored file, replaced atomically:
`{"version": 1, "source": "Main" | "Showdown", "time": <UTC ISO>, "players": [<every field ETR sent>]}`. `time` is
ETR's update time for Main and the fetch time for Showdown, which has no reliable ETR time. A fetch with nothing newer,
or with a missing, empty or invalid dataset, leaves an existing file as is. A failed save is logged as
`NFL_SAVE_FAILED` and changes neither the worksheet write nor the NBA run. The file it leaves is stale, so it is removed and the
next fetch saves again even when nothing is newer; nothing is read back from the Sheet.
(`services/nfl_saved.py`, `services/etr_nfl.py:_save_nfl`)

**Dashboard files.** Each uploader run builds `nfl_main.json`, `nfl_mini.json` and `nfl_showdown.json` from the saved rows and the
kickoff schedule (no ETR, no Sheet, no clock), so building twice from the same rows and schedule gives identical bytes and
never makes data look newer, and a builder change shows up on the next run:

```json
{"version": 1, "source": "Main", "time": "2026-12-18T00:36:57+00:00", "time_kind": "etr_updated_at", "players": [
  {"player": "…", "position": "QB", "team": "KC", "opponent": "DEN", "salary": 8800, "projection": 22.5,
   "points_per_1k": 2.56, "floor": 12, "ceiling": 30, "small_own": 14.4, "large_own": 15.2}]}
```

**Mini.** One page (`early-only-and-afternoon-only-dfs-projections`) is read at Saturday 3:30 PM and Sunday 12:20 PM and
3:25 PM ET, once per window with Main's session, locks and cooldown, and never on other days. Every DraftKings list on it
(`div.dk-early-late-weekly-projections`, titled `DraftKings NFL DFS Projections - <name>`) is a slate called `<name>`;
neither `data-id` nor a fixed set of names is relied on. Each row keeps ETR's fields plus `slate` and `updatedAt`, the
list's own `data-updated-at`; a row whose opponent has no rows in its list is left out. A list that can't be read is
logged and skipped; when none can, the saved file stays. There is no worksheet. The file is `source` `Mini`, `time` the
latest list time, with rows `player`, `position`, `team`, `opponent`, `slate`, `salary`, `projection`, `points_per_1k`,
`ceiling`, `own` (the one ownership number; no floor), `updated_at` and `kickoff`. A row's kickoff search starts at
its own `updated_at`'s ET date, so an old list left on the page gets its old kickoffs. The page lists a slate under
"Other slates" until its last known kickoff (never one with none known), keeps the slate on screen until another is
chosen, and opens Main for a remembered slate that is no longer listed. It shows the slate's own `updated_at`.
(`services/etr_nfl_mini.py`)

Showdown has `time_kind` `fetched_at` and players with `slate`, `salary`, `projection`, `points_per_1k`, `ceiling`,
`total_own`, `cpt_own`, `cpt_salary` and `cpt_projection`. A blank value is `null`; zero stays `0`.
`points_per_1k` is the projection per $1,000 of salary, rounded to two places. (`services/nfl_dashboard.py`)

**Kickoff.** A player has an optional `kickoff`, the game's start as a UTC ISO time; the web app formats it in US
Eastern, and a file without it still loads. ETR's NFL data has no date or time, so the uploader looks the game up in the
[nflverse schedule](https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv) (`gameday` and
`gametime` are Eastern). A Main row's game is its team and opponent; a Showdown row has one only when its slate has
exactly two teams. The game is the pair's first on or after the ET date of the file's `time`, at most 8 days later; no
match, or a team code the schedule lacks (logged as `NFL_SCHEDULE_UNKNOWN_TEAM`), leaves `kickoff` out. nflverse `LA`
is read as `LAR` and ETR `JAC` as `JAX`. While every week 18 game of a season has one kickoff, nflverse is listing
undecided times as 13:00, so they are treated as unknown. The CSV is cached for one hour in `nfl_schedule.csv`
(git-ignored; override with `NBA_SHEET_NFL_SCHEDULE_FILE`); a failed fetch (`NFL_SCHEDULE_FETCH_FAILED`) uses the last good
copy, and with none the files are built without kickoffs. A schedule failure never stops a build or an upload.
(`services/nfl_schedule.py`)

## Upload

`snapshot_upload.py` has its own cron line. With `NBA_SHEET_REQUEST_UPLOADS` on, a pipeline run with something new
also starts it, detached; its errors then go to `snapshot_upload.log` in the logs folder. One upload runs
and one waits; a further one logs `UPLOAD_COALESCED` and exits 0. One still going after 120 seconds, the wait
included, logs `UPLOAD_TIMEOUT` and fails. (`services/upload_lock.py`)

Each run first rebuilds the snapshot from
`run_results.json` (no ETR, FantasyLabs, Sheet, Discord or optimizer), so a deploy that changes the builder shows up on
the next run with no new ETR data. It also builds the three [NFL files](#nfl-files). It then puts each local file's exact
bytes to its R2 object (`browser_snapshot.json`, `nfl_main.json`, `nfl_mini.json`, `nfl_showdown.json`) as `application/json`,
overwriting it, whether or not the file changed. Last comes `etr_status.json` (`docs/etr-status.md`), which the
pipeline writes and the uploader only copies, as read before any build so it is never newer than the files; missing, it logs `ETR_STATUS_UPLOAD_SKIPPED reason=file_missing`.
(`services/snapshot_upload.py:upload_snapshot`)

It uploads whichever of the four data files exist. A missing file is logged (`SNAPSHOT_UPLOAD_SKIPPED
reason=snapshot_missing` for the snapshot, `NFL_UPLOAD_SKIPPED reason=file_missing` for an NFL file) and stops
nothing else; with an `R2_*` setting unset or blank (`docs/configuration.md`) it logs
`reason=r2_settings_unset`, uploads nothing and exits 0. A file that can't be built is logged
(`BROWSER_SNAPSHOT_FAILED`, `NFL_FILE_FAILED`) and its last good build is uploaded; for the snapshot a missing or
unreadable input is only a logged skip, and for an NFL file only missing saved rows are (`NFL_FILE_SKIPPED`): saved
rows that exist but are unreadable or of a newer format count as a failed build. A failed upload is logged as `UPLOAD_FAILED` and the remaining files still
upload. After all of them, any build or upload error makes the command exit nonzero (the first error's traceback is on
stderr). (`cli/snapshot_upload.py:run_cli`)

Example cron line, one minute after each 5-minute pipeline run, with its own log:

```cron
1-59/5 * * * * /path/to/nba_sheet/.venv/bin/python /path/to/nba_sheet/snapshot_upload.py >> /path/to/nba_sheet/logs/snapshot_upload.log 2>&1
```

The line runs the checkout's virtualenv directly, so run `uv sync` after pulling
to keep its dependencies current. `logs/` must exist before the first run, or the
redirect fails.

## Newer data

When the tab becomes visible again, the page asks again for the published data of the sport on screen, and for the
other sport when you next switch to it, each at most once a minute. It only offers what it finds, in a bar at the
bottom: **Load** shows the data already fetched, and dismissing hides the bar until different data is published. A
failed check is silent, including one blocked by an expired Cloudflare Access login. There is no check while an import
or the example is on screen (`web/src/newer-data.ts`).

Data is newer only if it is later **and** different, so a run or fetch that republishes the same data shows nothing.

- Snapshot: later means a later `source.updatedAt`, or an equal one with a later `capturedAt`; content is the slate,
  players, recommendation and `topLineups`. Loading carries over no edits, locks, exclusions or Mine, and the bar says
  so when there are any.
- NFL file: later means a later `time`, and content is the players. Each source is compared with its own.

## Sport

The page opens on the sport last chosen in this browser, NBA when none has been saved or storage is unavailable.
Opening on NFL asks for no NBA data until NBA is chosen.

## NBA pages

NBA has two tabs. **Lineup** (the default) switches between **Built-in**, the published recommendation, and **Mine**,
the browser solve. **Players** is the whole pool. Tapping a player on either opens projection, Lock, Exclude and Undo
changes. The change bar counts what has not been solved yet and offers Optimize and Reset. Optimize switches to Mine:
a lineup already there stays on screen while solving, otherwise a loading skeleton appears after 300 ms, and Cancel or
a failure returns to the tab you were on. From 1100 px there are no tabs: the lineup is on the left, the chart and the
player table on the right, and the chart names the lineup's players where there is room. "Open NBA on" in Slate
details remembers the opening tab in this browser. Mine is not saved: a reload opens on Built-in with the saved edits
pending, and a new snapshot drops it.

Once a projection is edited, both lineups are scored with the edited values, so raising a player cannot flatter Mine
alone. Built-in's players never change. A green check marks players in the lineup being viewed, and the `topLineups`
badge ("4/5") is left out, with its key, when the snapshot has none. The pipeline's lineups do not change with browser
edits.

Each lineup's projected total is on its Built-in or Mine tab; the row under the tabs has salary used and left, Copy and
CSV (Export CSV). The key to the table's marks is in Slate details. Stale data, and a source time ahead of the clock, show a warning under the title. Aging data shows only its age
there; the advice is in Slate details under the source's update time.

## Requested uploads

A pipeline run can ask for an upload as soon as it has something new (after the ETR check is recorded, after the run
results are saved, and after the NFL step). `services/upload_request.py` starts `snapshot_upload.py --requested` as a
detached process and never waits for it; a failed start is logged and swallowed.

- Off unless `NBA_SHEET_REQUEST_UPLOADS` is `1`, `true`, `yes` or `on`. Only the production machine sets it.
- The uploader locks itself, so scheduled and requested uploads follow one rule: `snapshot_upload.running.lock` and
  `snapshot_upload.waiting.lock` in the repo root (`NBA_SHEET_UPLOAD_LOCK_DIR` overrides). One upload runs and one
  waits; a further request logs `UPLOAD_COALESCED` and exits successfully. These are not the file the schedule locks.
- An upload, wait included, ends after 120 s (`UPLOAD_TIMEOUT`) and releases its locks.
- Each upload logs `UPLOAD_STARTED trigger=scheduled|requested`.
