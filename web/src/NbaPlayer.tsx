import { Ban, Check, Lock } from "lucide-react";
import type { Player } from "./model";
import { money, shortMoney } from "./model";
import { tipoffText, valueOf } from "./nba";
import type { TopLineups } from "./snapshot";

export const TOP_NOTE = "The pipeline builds them from the Sheet's required and ignored players, so they don't change with edits made here.";
export const topLabel = (count: number, total: number) => `In ${count} of the pipeline's top ${total} lineups`;

export function TopChip({ id, top }: { id: string; top?: TopLineups }) {
  const count = top?.appearances.get(id);
  if (!top || !count) return null;
  const label = topLabel(count, top.count);
  return <span className="nba-top" role="img" aria-label={label} title={`${label}. ${TOP_NOTE}`} data-all={count === top.count}>{count}/{top.count}</span>;
}

export function TopKey({ top }: { top: TopLineups }) {
  const count = Math.min(3, top.count);
  return <span className="nba-key"><span className="nba-top" aria-hidden="true">{count}/{top.count}</span>In {count} of the top {top.count} lineups</span>;
}

export const InMark = () => <span className="nba-in" aria-hidden="true"><Check size={10} strokeWidth={4} /></span>;

export function StateMark({ player }: { player: Player }) {
  if (player.captain) return <em className="nba-tag nfl-ctag">CPT<span className="sr-only"> pick</span></em>;
  if (!player.locked && !player.excluded) return null;
  return <span className="nba-mark" role="img" aria-label={player.locked ? "Locked" : "Excluded"}>
    {player.locked ? <Lock size={13} aria-hidden="true" /> : <Ban size={13} aria-hidden="true" />}
  </span>;
}

export const Positions = ({ player }: { player: Player }) => <span className="nba-positions">
  {player.positions.map((position, index) => <span key={position}>{index > 0 && "/"}<span className="sheet-pos" data-pos={position}>{position}</span></span>)}
</span>;

/** ` · 7:30 PM` after the team, or nothing when the tip-off is unknown. */
export const TipoffTime = ({ player, days, short, separator = " · " }: { player: Player; days: boolean; short: boolean; separator?: string }) => {
  const text = tipoffText(player.tipoff, { days, short });
  // A row's weekday is its own element, so the narrowest phones can drop it.
  const day = short && days ? text.slice(0, text.indexOf(" ") + 1) : "";
  return text ? <span className="nba-tip">{separator}{day && <span className="nba-day">{day}</span>}{text.slice(day.length)}</span> : null;
};

const Missing = ({ what }: { what: string }) => <><span aria-hidden="true">–</span><span className="sr-only">{what}</span></>;

/** A salary that stays short on screen and whole when read aloud. */
export const Salary = ({ value }: { value: number }) => <>
  <span aria-hidden="true">{shortMoney(value)}</span><span className="sr-only">{money(value)}</span>
</>;

export function ValueText({ player }: { player: Player }) {
  const value = valueOf(player);
  return value === undefined ? <Missing what="no value" /> : <><span className="sr-only">Points per $1K </span>{value.toFixed(2)}</>;
}

export const Ownership = ({ player }: { player: Player }) =>
  player.ownership === undefined ? <Missing what="ownership not available" /> : <>{player.ownership.toFixed(1)}%</>;
