import { formatNfl, opponentText, type NflPlayer } from "./nfl";
import type { Player } from "./model";
import { isEdited } from "./nba";

/** "$6.3K", from the file's full dollars. */
export const salaryText = (salary: number) => (Number.isFinite(salary) ? formatNfl(salary, "money") : "");
export const oneDecimal = (value: number | undefined) => (value !== undefined && Number.isFinite(value) ? value.toFixed(1) : "");

/** "BRK vs CDR": the team and whom they play. */
export const matchup = (row: NflPlayer) => [row.team, opponentText(row.opponent)].filter(Boolean).join(" ");

const finite = (value: number | undefined) => (value !== undefined && Number.isFinite(value) ? value : null);

/** ETR's row as the user has it: their projection, and the captain projection and value that follow from it. */
export function editedRow(row: NflPlayer, player: Player, source: Player): NflPlayer {
  if (!isEdited(player, source)) return row;
  const captain = finite(player.captainValue?.projection);
  return {
    ...row,
    projection: finite(player.projection),
    ...(captain === null ? {} : { cpt_projection: captain }),
    points_per_1k: player.salary > 0 && Number.isFinite(player.projection) ? player.projection / (player.salary / 1000) : null,
  };
}
