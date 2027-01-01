# Lineup check

One Discord message per NBA slate, shortly before its first game, saying whether the ETR
lineup people may have copied earlier is still current. It goes to the lineup webhook, with no
mentions, and only covers the ETR Metric. (`services/lineup_check.py`,
`services/lineup_check_message.py`)

## When it sends

- Once per slate, in the first run that decides it within 15 minutes before the slate's first
  game. A run decides after its ETR check, and a run with a new lineup after the solve.
- The slate's first game is the earliest tip-off among the teams in the lineup's ETR table. It
  can be later than the day's first game, which the **Slate window** and **Pre-tip attempt**
  still follow. (`services/slate_window.py:production_day_tipoffs`)
- Runs with nothing new, or with no ETR data, send it from the saved lineup, so it needs no new
  data.
- Nothing is sent after that game starts, on a day with no games, when the schedule cannot be
  read, or without an ETR lineup computed today.
- A run that had ETR projections but got no ETR lineup from them (an infeasible solve) sends
  nothing, and leaves the saved lineup unchecked until a later run computes one.
- While a change to locked or ignored players is pending (`docs/outputs.md`), the saved lineup is
  not vouched for: neither ✅ nor 🔄 is sent from it. ⚠️ still is.
- A failed send is retried by the next run while the game has not started, then dropped.
- It makes no ETR requests and changes no cooldown rule.
- An error in the check is logged as `LINEUP_CHECK_FAILED` and changes nothing else in the run.

## Overlapping runs

Runs can overlap, so a lock file beside the state (`optimized_lineups.run.lock`) keeps the saved
lineup unchecked while another run may be changing it. (`services/run_lock.py`)

- Every run shares the lock from before its ETR check until its notifications are done.
- A run with nothing new, or with no ETR data (after its notifications), then takes it alone,
  without waiting, and only then loads the state. While another run holds it, it sends and saves
  no check; a later run checks.
- A run with new data is never skipped. It waits up to 60 seconds for a check that has the lock,
  then goes on and sends no check of a lineup it solves.
- Two runs with new data are not serialized. Each knows the Sheet as it was when it started, so
  one that started before a locked or ignored player change can still send a check, or save its
  lineup over a newer one. In the second case the change is usually pending again and is solved
  again; not if the older run saves while the newer one is still writing its final outputs.
- The OS drops the lock when a process ends, however it ends. If it cannot be taken at all, the
  error is logged as `LINEUP_RUN_LOCK_FAILED` and only the check is skipped.

## Messages

All names and numbers below are made up.

The players have not changed in this run:

> **✅ Lineup check: no changes since 4:10 PM**
> First game 7:00 PM ET · 254.3 points
> Alder, Birch, Cedar, Dogwood, Elm, Winter, Gum, Hazel
> *Projections updated 6:42 PM*

The time is when the set of players last changed, announced or not. A slot change alone does
not count. It is left out when the players have not changed since the state first saved it.

The players changed in this run:

> **🔄 Lineup check: 2 swaps just now**
> First game 7:00 PM ET · 253.9 points
> **Out:** Birch, C.Winter
> **In:** Ilex, D.Winter
> *Projections updated 6:42 PM*

This one replaces the run's ETR lineup alert, and the alert's baseline moves on as if it had
been sent. The swaps are counted from the last lineup the channel saw. If it fails to send, the
alert stays undelivered: the check is retried before the game, and the alert itself is re-sent
by a later run with new data. If the lineup is back to the posted one by then, the check sends
"no changes" instead, and that settles the alert.

A run with new data leaves some changes to the alert and sends no check; the next run checks:

- the day's first lineup, since nobody has an earlier one from today;
- a change when no lineup has ever been posted;
- an alert still owed from an earlier run, which re-sends.

A run with nothing new, or with no ETR data, does not re-send alerts, so it checks the saved
lineup even while one is owed.

The projections are too old to vouch for:

> **⚠️ Lineup check: projections may be out of date**
> First game 7:00 PM ET · last updated 5:05 PM
> Check for late news before you lock your lineup.

This replaces either of the others when no ETR check has succeeded for 60 minutes, or the
checks' status is unknown. The age of the projections themselves does not count: ETR may simply
have published nothing newer. It is not sent when the
"ETR is stale going into lock" alert (`docs/etr-diagnostics.md#discord-alerts`) already went
out for the slate.

When the latest check failed or was held back but one succeeded within 60 minutes, the first
two messages end with:

> ⚠️ *Couldn't check for newer projections since 6:34 PM*

Each message is a Components V2 card with the dashboard button (`dashboard_url`), falling
back to the same text.

## Settings

`lineup_check_notification_enabled` (default `true`; environment override
`LINEUP_CHECK_NOTIFICATION_ENABLED`) turns off only this message. `send_notifications: false`
or ETR turned off in `notify_lineups` turns it off too.

## State

The ETR entry of `optimized_lineups.json` holds a `lineup_check` object: when the lineup was
computed, when its players last changed, the slate's teams, ETR's update time, the projection
snapshot of a swaps message that failed to send, and the slate already checked. State without it loads as before.
(`services/types.py:LineupCheckState`)
