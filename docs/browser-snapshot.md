# Browser snapshot contract

The browser imports one complete saved slate snapshot as JSON. The import is a
local file operation; no endpoint, sheet, credential, or publishing integration
is involved. The dashboard keeps the recommendation immutable and uses the
matching pool for personal optimizer work.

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
    { "id": "stable-player-id", "name": "Player Name", "team": "BOS", "positions": ["SG", "SF"], "salary": 6500, "projection": 32.6, "minutes": 34 }
  ],
  "recommendation": {
    "picks": [{ "playerId": "stable-player-id", "slot": "SG" }],
    "points": 32.6,
    "salary": 6500
  }
}
```

The abbreviated example above is not importable: a real recommendation needs
all eight slots and a sufficiently complete pool. Import validation checks
unique player IDs, finite values, known eligibility, one player per slot,
slot eligibility, positive recommendation projections, exact salary and point
totals, and the configured cap. The recommendation references IDs in the same
snapshot pool so later slate updates cannot silently change its players.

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
result. The default practice player pool has no recommendation or timestamps.

## Pipeline mapping still required

`lineup_pipeline.py` produces ETR, Averaged, and FL recommendations from their
projection tables and adds late-swap slot assignments. `final_outputs.py` writes
those lineups to the AdamOpto sheet. `optimized_lineups.json` is notification
state, not a browser API. A future read-only exporter must source a canonical
recommendation and matching underlying projection pool, preserve player IDs,
eligibility, salary, selected metric, source timestamp, and capture time, then
validate one exported artifact with this parser. No live Sheet read or
publishing path is part of this milestone.
