# nba_sheet

Builds NBA DraftKings projections and optimized lineups from ETR and FantasyLabs, writes them to a Google Sheet, and posts lineup changes to Discord.

## Language

**Metric**:
The projection basis a lineup is optimized for: ETR, FL, or Averaged (the mean of ETR and FL).
_Avoid_: lineup type, source

**Opto**:
The highest-projected legal lineup for a set of projections: on NBA one per Metric, on NFL one per slate (the Main slate, or one Showdown game).
_Avoid_: optimal lineup, canonical lineup

**Locked player**:
A player the user requires in their lineup. An NFL Showdown captain is also a Locked player. Not the same as **Lock**, which is a game starting.
_Avoid_: lock (unqualified)

**Lineup tie-break**:
How the Python optimizer and the browser optimizer pick one lineup when several tie on projected score. For NBA, in order: (1) highest projected score; (2) among lineups within the score tolerance of 1e-6 of the best score (projections carry about two decimals, so distinct lineup totals differ by thousands of times that, while float summation noise and the solver's feasibility tolerance sit below it), highest total salary; (3) among those tied on salary too, the lineup that holds the lowest player IDs (compared as strings, lowest ID first; a lineup containing the lowest ID wins, then the next lowest, and so on; IDs are assumed ASCII/BMP, where Python's code-point order and JavaScript's UTF-16 order agree). It is a lexicographic multi-solve, not a weighted objective: each stage keeps only lineups that match the earlier stages' result, so lineups that are not tied are never affected. Only players with a positive projection (and, in Python, a salary) can be picked, in both solvers. It decides the set of players; which slot a player fills is not specified. NFL lineups, which the Python optimizer does not build, stop after (2): among those tied on score and salary any one may be picked. It is still repeatable, because the browser lists NFL players in ID order in the model, so the same rows and choices give the same lineup whatever order the rows arrive in. A change to the pool, even to a player outside the lineup, may pick another of the tied lineups. Implemented in `Optimizer._solve_tie_broken` (Python) and `solveLineup` (`web/src/solver.ts`); the `optimizer_drift` tests check they agree.
_Avoid_: tiebreaker, epsilon weighting

**Projection field**:
A column in a projection table that a Metric scores players on, such as "DK Points" or "Avg DK Points". Not a Metric itself.
_Avoid_: metric, scoring metric

**Player delta**:
The change in a player's projected points or minutes for a Metric since that Metric's last lineup notification.
_Avoid_: delta, player change

**Swap**:
A player who entered an Opto in place of one who left it since the baseline Opto. A player who only changed roster slot is not a Swap.
_Avoid_: change, replacement

**Rebuild**:
An Opto change with more than 3 Swaps.
_Avoid_: full change, overhaul

**Move**:
A player in both the old and new Opto whose roster slot changed. Not a Swap.

**Opto comparison**:
A Metric's new Opto compared with an earlier baseline Opto for the same Metric: the Swaps, the Moves, whether it is a Rebuild, and each Opto's total points.
_Avoid_: lineup diff

**Lock**:
The tip-off of a player's game, after which they can't be swapped.

**ETR session refresh**:
A renewal of NBA Sheet's access to ETR, confirmed when the cron job's environment can retrieve usable DraftKings projections.

**ETR cooldown**:
The persisted period (kept in `etr_cooldown.json`, path override `NBA_SHEET_ETR_COOLDOWN_FILE`) during which NBA Sheet makes no ETR network calls (requests login, requests projections GET and browser fallback alike) and keeps the previous ETR cache. When it allows an attempt the run tries the requests path first and, if that fails, runs the browser fallback at most once. A failed fetch starts 1 h, doubling to the cap in force; a failed requests login (category `requests_login_failed`) starts or extends it even if the browser fallback then succeeds, and the browser's projections are still used; a rate limit (HTTP 429) stops the attempt and uses the ordinary backoff, while an account-blocked page stops the attempt and starts the cap in force; only a usable requests-path fetch clears it (a browser success does not). This amends #187 story 12, under which a failed requests login had its own backoff and left the browser fallback running (#218). `--force-update` does not bypass it. Deleting the state file resets the cooldown. On top of it, a minimum fetch interval since the last ETR contact attempt (the interval of the moment of the check) also skips ETR; `--force-update` does not bypass it, and when both apply the later resume time is reported. Interval and cap follow the **Slate window**.

**ETR outcome**:
What one contact with ETR produced: delivered (by requests or by the browser fallback, with the projections), not published yet, failed with a category, skipped because another run held the browser lock, or not attempted because the **ETR cooldown** denied contact. `record_outcome` writes it to the cooldown exactly one way: a requests delivery or a not-published answer clears the cooldown, a browser delivery marks it for the alerts and leaves the cooldown as it was, a failure extends it, a lock-held skip hands back the **Pre-tip attempt**, and a not-attempted run records nothing. A failed requests login is recorded separately and is not an outcome.

**Slate window**:
The span from 60 min before the day's first tip until its last tip (Eastern slate date; first and last tip come from the schedule cache, then the NBA schedule service, never ETR). Inside it the ETR fetch interval is 5 min and the cooldown cap 30 min. Before it the interval is 15 min, the cap 4 h, and a cooldown resume time never extends past the window start. NBA ETR polling starts at the earlier of Eastern noon and 30 min before first tip and stops at last tip. A confirmed day with no games skips NBA polling. When the schedule is unavailable (logged at WARNING), NBA polling waits until 11:30 AM Eastern, then uses the 15 min interval and a 30 min cooldown cap because the window may be open. Tips belong to their Eastern calendar date.

**Pre-tip attempt**:
The one ETR attempt per slate allowed in the 15 min before first tip, which overrides the minimum fetch interval and cooldowns for failures other than an account block or rate limit. A run that skips ETR because another browser login holds the lock does not use it up. Its marker is `pre_tip_attempt_slate` in `etr_cooldown.json`.

**ETR check**:
One attempt to learn whether ETR has newer projections for a dataset (NBA, or NFL Main, Mini or Showdown). It succeeds even when nothing is newer or nothing is posted yet; a skip is not a check. The status file (`docs/etr-status.md`) records it.

**Check state**:
Where a dataset's checks stand: **running** (due now or within the schedule), **paused** (the ETR cooldown holds contact after a failure) or **closed** (outside the check windows).

**Alert marker**:
A field in `etr_cooldown.json` that records an ETR Discord alert already sent (`alerted`, `stale_alerted_slate`, `failing_alerted_slate`), so each alert is sent once per slate. A recovery clears the markers, including a run whose projections came from the browser fallback (the cooldown stays).

**Lineup notification run**:
One pass, within a pipeline run, over every Metric's new Opto: decide whether its lineup notification sends, send it (with any Top-N update), and record the Metric's notification state.
_Avoid_: notification pipeline, run (unqualified)

**Lineup check**:
The one message per slate, sent in the 15 min before its first game, that says whether the ETR Opto is still current (`docs/lineup-check.md`).
_Avoid_: final lineup, confirmation
