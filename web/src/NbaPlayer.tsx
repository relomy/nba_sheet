import type { Player } from "./model";
import { money, shortMoney } from "./model";
import { tipoffText } from "./nba";
import type { TopLineups } from "./snapshot";

export const TOP_NOTE = "The pipeline builds them from the Sheet's required and ignored players, so they don't change with edits made here.";
export const topLabel = (count: number, total: number) => `In ${count} of the pipeline's top ${total} lineups`;

export function TopChip({ id, top }: { id: string; top?: TopLineups }) {
  const count = top?.appearances.get(id);
  if (!top || !count) return null;
  const label = topLabel(count, top.count);
  return <span className="nba-top" role="img" aria-label={label} title={`${label}. ${TOP_NOTE}`} data-all={count === top.count}>{count}/{top.count}</span>;
}

/** ` · 7:30 PM` after the team, or nothing when the tip-off is unknown. */
export const TipoffTime = ({ player, days, short, separator = " · " }: { player: Player; days: boolean; short: boolean; separator?: string }) => {
  const text = tipoffText(player.tipoff, { days, short });
  // A row's weekday is its own element, so the narrowest phones can drop it.
  const day = short && days ? text.slice(0, text.indexOf(" ") + 1) : "";
  return text ? <span className="nba-tip">{separator}{day && <span className="nba-day">{day}</span>}{text.slice(day.length)}</span> : null;
};

/** A salary that stays short on screen and whole when read aloud. */
export const Salary = ({ value }: { value: number }) => <>
  <span aria-hidden="true">{shortMoney(value)}</span><span className="sr-only">{money(value)}</span>
</>;
