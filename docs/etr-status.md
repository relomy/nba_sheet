# ETR status file

`etr_status.json` tells a browser when each dataset was last checked against ETR, how the latest attempt went and
when the next check is due, without the browser knowing the schedule. The pipeline writes it (`config.py:etr_status_path`),
`snapshot_upload.py` uploads the local file on every run, whether or not anything changed (`docs/browser-snapshot.md#upload`),
and the Worker serves it at `GET /api/etr-status` behind the same Access check as the data files
(`docs/deploy-dashboard.md#snapshot-object`). Writing it never changes how often or when ETR is contacted, and a
failed write (`ETR_STATUS_WRITE_FAILED`, or `ETR_STATUS_WRITE_SKIPPED` when another run holds the lock for a
second) or upload (`UPLOAD_FAILED`) stops nothing else. (`services/etr_status.py`)

## Shape

```json
{
  "version": 1,
  "sources": {
    "nba": {
      "checkedAt": "2026-12-12T19:00:00+00:00",
      "lastResult": "ok",
      "updatedAt": "2026-12-12T17:30:12+00:00",
      "checks": "running",
      "nextCheckAt": "2026-12-12T19:05:00+00:00",
      "writtenAt": "2026-12-12T19:00:00+00:00",
      "overdueAt": "2026-12-12T19:20:00+00:00",
      "changedAt": null
    }
  }
}
```

`sources` holds `nba`, `main`, `mini` and `showdown`. Any of them may be absent until first reported, and the route
answers 404 until the first upload. Times are ISO 8601 in UTC, or `null` when unknown; none is ever made up. Compare
them as instants, not as strings.

| Field | Meaning |
| --- | --- |
| `checkedAt` | The last successful check, including one that found nothing newer or no projections posted yet. A failed, skipped or cooldown-blocked attempt never moves it. |
| `lastResult` | The latest attempt that reached a verdict: `"ok"`, `"failed"`, or `null` for none yet. A skip keeps it. |
| `updatedAt` | ETR's own update time as of `checkedAt`. `null` for Showdown and when ETR's page gave none. |
| `checks` | `"running"`: a check is due now or within the schedule. `"paused"`: the ETR cooldown is holding contact after a failure. `"closed"`: outside the check windows. |
| `nextCheckAt` | When the next check is due; `null` when unknown. |
| `writtenAt` | When the pipeline last reported this entry. |
| `overdueAt` | Past this, the pipeline has stopped or a due check is not happening. |
| `changedAt` | Showdown only: the fetch time of the last fetch whose content differed. `null` for the others. |

## What the browser shows

The first state that applies wins:

1. **Overdue:** now is later than `overdueAt`.
2. **Failing:** `checks` is `"paused"`, or `lastResult` is `"failed"`.
3. **Update:** the page holds newer data ("update ready", even when the status has seen newer still), or `updatedAt`
   (Showdown: `changedAt`) is later than the loaded file's time (NBA `source.updatedAt`, NFL `time`) and the page holds
   nothing newer to load ("update on the way", and "update delayed" once the page has seen that version for 30
   minutes).
4. **Closed:** `checks` is `"closed"`. Show `nextCheckAt`; when it is `null`, "checks resume next game day". NFL is
   checked only a few times a day, so `main`, `mini` and `showdown` are closed between checks: with `nextCheckAt`
   within the next six ET calendar days they read as up to date, and are closed only when it is further off or `null`.
5. **Up to date.**

Showdown has no ETR update time: its "Changed" time is the earlier of `changedAt` and the file's `time`, since the
file's can be later than the last real change.

Do not add a grace period to `nextCheckAt`: `overdueAt` already has one. A due time that has passed reads "any
minute" until the entry is overdue.

The status has no time for when a version was found, so the 30 minutes run from when this page first read it: ETR's
own update can be hours older than the day's first check. Data published again with the same content is not an
update: the page takes on its time without a notice. A lineup solved again on the same ETR time is offered as an
"Updated lineup" ("Updated projections"), not as new from ETR.

A newer NFL file can drop the slate on screen or change only other slates. Nothing is then on the way for that slate,
up to that file's time.

## Overdue

The cron runs the pipeline at least every 5 minutes all day and refreshes every entry it reports, closed or not.
A run that solves lineups also rewrites the NFL entries before the solve, since its NFL step comes after it.
`overdueAt` is 20 minutes after the earlier of `writtenAt` and `nextCheckAt`, which covers a slow browser fetch and the
upload after it. A due time that passes with no attempt, while checks are running, stays in `nextCheckAt`, so a check
that silently never happens goes overdue too.

## Notes and limits

- NBA `nextCheckAt` is `null` after the last tip until midnight Eastern, and on a day with no games: tomorrow's
  schedule is not looked up for this.
- NBA is reported when it is checked, which can be before the run finishes, and the published snapshot can follow up
  to one upload cycle later. Until then the browser says an update is on the way.
- An NFL attempt that raises counts as failed, also when its publication failed (a Sheet write, for example) or the
  error came before ETR was contacted.
- A block or rate-limit page at the NBA sign-in counts as a failed check for that run.
- If saving Main or Showdown rows for the dashboard fails (`NFL_SAVE_FAILED`), the status still says `ok` while the
  data file is behind.
- NFL `nextCheckAt` is the next window that has not been checked yet, looking past the off-season.
