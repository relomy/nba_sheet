import { opponentText, type NflPlayer } from "./nfl";
import { kickoffDays, kickoffText, matchup } from "./nfl-view-model";

/** A kickoff to show after a row's matchup: `{ days, short }` when the slate is Main, else none. */
export type KickoffStyle = { days: boolean; short: boolean } | null;

/** Only Main and the other classic slates show a kickoff on a row; a two-team Showdown has it in its label. */
export const kickoffStyle = (rows: NflPlayer[], phone: boolean, showdown: boolean): KickoffStyle =>
  showdown ? null : { days: kickoffDays(rows), short: phone };

/** "vs DEN · 4:25 PM": the opponent column's text, with the kickoff when there is one. */
export const opponentCell = (row: NflPlayer, kickoff: KickoffStyle) =>
  [opponentText(row.opponent), kickoff && kickoffText(row, kickoff.days, kickoff.short)].filter(Boolean).join(" · ");

/** "KC vs DEN · 4:25 PM", kept on one line; the time follows only when `kickoff` is set and the row's is known. */
export function Matchup({ row, kickoff, separator = " · " }: { row: NflPlayer; kickoff: KickoffStyle; separator?: string }) {
  const time = kickoff ? kickoffText(row, kickoff.days, kickoff.short) : "";
  return <span className="nfl-nw">{matchup(row)}{time && `${separator}${time}`}</span>;
}
