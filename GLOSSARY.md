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
