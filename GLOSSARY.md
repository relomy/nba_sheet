# nba_sheet

Builds NBA DraftKings projections and optimized lineups from ETR and FantasyLabs, writes them to a Google Sheet, and posts lineup changes to Discord.

## Language

**Metric**:
The projection basis a lineup is optimized for: ETR, FL, or Averaged (the mean of ETR and FL).
_Avoid_: lineup type, source

**Opto**:
The optimized lineup for a Metric.
_Avoid_: optimal lineup, canonical lineup

**Projection field**:
A column in a projection table that a Metric scores players on, such as "DK Points" or "Avg DK Points". Not a Metric itself.
_Avoid_: metric, scoring metric

**Player delta**:
The change in a player's projected points or minutes for a Metric since that Metric's last lineup notification.
_Avoid_: delta, player change

**Swap**:
A player who entered an Opto in place of one who left it since the Metric's last lineup notification. A player who only changed roster slot is not a Swap.
_Avoid_: change, replacement

**Rebuild**:
An Opto change with more than 3 Swaps.
_Avoid_: full change, overhaul

**Move**:
A player in both the old and new Opto whose roster slot changed. Not a Swap.

**Opto comparison**:
A Metric's new Opto set against a chosen baseline Opto: its Swaps, its Moves, whether it is a Rebuild, and both Optos' total points. The send decision and the lineup notification each make their own, against different baselines.
_Avoid_: lineup diff, lineup change

**Lock**:
The tip-off of a player's game, after which they can't be swapped.

**ETR session refresh**:
A renewal of NBA Sheet's access to ETR, confirmed when the cron job's environment can retrieve usable DraftKings projections.

**Lineup notification run**:
One pass, within a pipeline run, over every Metric's new Opto: decide whether its lineup notification sends, send it (with any Top-N update), and record the Metric's notification state.
_Avoid_: notification pipeline, run (unqualified)
