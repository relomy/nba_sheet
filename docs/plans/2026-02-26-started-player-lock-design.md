# Started-Player Locking Design (NBA Sheet)

## Problem

Lineups are re-optimized repeatedly during a slate. Players that were in an optimized lineup at lock can be removed in later runs after their game has already started.

## Goal

Add per-metric started-player locking behavior that uses prior lineup state and tipoff timestamps to influence optimizer constraints across reruns.

## Scope

- Repository: `nba_sheet`
- Applies per metric: `ETR DK Points`, `FL DK Points`, `Averaged DK Points`
- Lock source: prior stored lineup for the same metric from `optimized_lineups.json`
- Lock timing: player is considered started when `now_utc >= TipoffUtc`

## Final Behavior

For each metric optimization run:

1. Load prior lineup for that metric (if available).
2. Derive `locked_started` names where prior lineup row has parseable `TipoffUtc` and tipoff is in the past.
3. Apply ignore precedence:
   - `effective_locked = locked_started - ignored_players`
4. Try optimization in this exact order:
   1. `effective_locked + manual_required`
   2. `manual_required`
   3. `effective_locked`
5. Use first successful result.
6. If all attempts fail, reuse the prior lineup for that metric unchanged.

## Rationale For Attempt Order

- Attempt 1 keeps both lock intent and manual constraints when feasible.
- Attempt 2 prioritizes explicit manual requirements if strict lock+required is infeasible.
- Attempt 3 still allows a lock-only fallback before abandoning the metric.
- Final fallback preserves continuity and avoids silently dropping the metric from sheet output.

## Conflict Rules

- If a player appears in both `locked_started` and ignored list, ignored wins (player removed from lock attempts).
- This is intentional to support post-lock manual override behavior.

## Logging Requirements

Per metric, emit structured warnings/info for:

1. Detected `locked_started` names.
2. Names removed from lock due to ignore overlap.
3. Attempt start/failure/success for each of the three required sets.
4. Reuse of prior lineup when all attempts fail.

## Edge Cases

- Missing/invalid `TipoffUtc` in prior lineup row: row is not lock-eligible.
- No prior lineup for metric: no lock set for that metric.
- Duplicate names across constraint sets: dedupe before passing to optimizer.

## Test Coverage Targets

1. Derive started locks from prior lineup timestamps.
2. Remove ignored names from `effective_locked`.
3. Verify attempt order: strict -> manual -> lock.
4. Verify first success short-circuits later attempts.
5. Verify prior-lineup fallback when all attempts fail.
