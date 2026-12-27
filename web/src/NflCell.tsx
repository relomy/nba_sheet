import { formatNfl, NFL_COLUMNS, opponentText, type NflPlayer, type NflSource } from "./nfl";
import type { NflGroup } from "./nfl-columns";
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

/** One phone column: its first value on top, the rest stacked beneath. */
export function StackedCell({ source, group, player, sortKey, edited }: {
  source: NflSource; group: NflGroup; player: NflPlayer; sortKey: string;
  /** The class that marks the user's own projection. */
  edited?: string;
}) {
  const value = (key: string, labelled: boolean) => {
    const column = NFL_COLUMNS[source].find((item) => item.key === key)!;
    const text = formatNfl(player[key], column.format);
    if (text === "") return null;
    const classes = [sortKey === key && "sheet-sorted", key === "projection" && edited].filter(Boolean).join(" ");
    return <span className={classes || undefined}>{labelled && <span className="sr-only">{column.label} </span>}{text}</span>;
  };
  const [top, ...rest] = group.keys;
  // Main's two ownership numbers share the heading "Own", so both say which field they are.
  const labelTop = top === "small_own";
  let beneath: React.ReactNode = rest.map((key) => <span key={key}>{value(key, true)}</span>);
  if (group.id === "proj" && source === "main") {
    const [floor, ceiling] = [value("floor", true), value("ceiling", true)];
    // A lone end of the range says which it is: a bare dash before a number would read as a minus sign.
    if (floor && ceiling) beneath = <>{floor}<span aria-hidden="true">–</span><span className="sr-only">, </span>{ceiling}</>;
    else if (floor) beneath = <><span aria-hidden="true">floor </span>{floor}</>;
    else beneath = ceiling && <><span aria-hidden="true">ceil </span>{ceiling}</>;
  }
  return <td>{value(top, labelTop)}{rest.length > 0 && <small>{beneath}</small>}</td>;
}
