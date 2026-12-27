import { useState } from "react";
import { Ban, Check, Copyright as CircleC, Lock } from "lucide-react";
import type { Player } from "./model";
import { money, shortMoney } from "./model";
import { shortName } from "./table-parts";
import { editText, isEdited, nextHalfPoint, parseProjection, tipoffText, valueOf } from "./nba";
import type { TopLineups } from "./snapshot";
import type { PlayerActions } from "./useLineupSession";

/** Which row is open, and what its panel can do. */
export type RowEditor = { open: string | null; onOpen: (id: string | null) => void; actions: PlayerActions };

const TOP_NOTE = "The pipeline builds them from the Sheet's required and ignored players, so they don't change with edits made here.";
const topLabel = (count: number, total: number) => `In ${count} of the pipeline's top ${total} lineups`;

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
  return text ? <span className="nba-tip">{separator}{text}</span> : null;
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

/** Keeps what is being typed until the field is left, so "33." can become "33.5". */
function ProjectionStepper({ player, onProject }: { player: Player; onProject: (projection: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  // An NFL player can have no projection to start from.
  const value = Number.isFinite(player.projection) ? player.projection : null;
  const step = (direction: 1 | -1) => { setDraft(null); onProject(nextHalfPoint(value ?? 0, direction)); };
  return <div className="nba-step">
    <button type="button" onClick={() => step(-1)} aria-label="Lower projection to the next half point">−</button>
    <input type="text" inputMode="decimal" autoComplete="off" aria-label={`Projection for ${player.name}`} value={draft ?? (value === null ? "" : editText(value))}
      onChange={(event) => {
        setDraft(event.target.value);
        const next = parseProjection(event.target.value);
        if (next !== null) onProject(next);
      }}
      onBlur={() => setDraft(null)}
      onKeyDown={(event) => { if (event.key === "Enter" && !event.metaKey && !event.ctrlKey) event.currentTarget.blur(); }} />
    <button type="button" onClick={() => step(1)} aria-label="Raise projection to the next half point">+</button>
  </div>;
}

/** NFL Showdown's side of a player: both sets of numbers, and who the captain is now if it is someone else. */
function CaptainNumbers({ player }: { player: Player }) {
  const numbers = (value?: { salary: number; projection: number }) => (value && Number.isFinite(value.salary) && Number.isFinite(value.projection)
    ? `${shortMoney(value.salary)} · ${value.projection.toFixed(1)} pts` : "no numbers");
  return <dl className="nfl-both"><div><dt>Flex</dt><dd>{numbers(player)}</dd></div><div><dt>Captain</dt><dd>{numbers(player.captainValue)}</dd></div></dl>;
}

function captainNote(player: Player, otherCaptain: string | null): string {
  if (!player.captainValue) return "ETR sent no captain numbers, so this player can only be FLEX.";
  if (player.captain) return "Your captain in the next lineup you optimize.";
  if (!otherCaptain) return "Lock: any slot. Captain: the CPT slot.";
  const short = shortName(otherCaptain);
  return `Captain is ${short ? `${short.initial}. ${short.rest}` : otherCaptain}. Choosing this player moves it.`;
}

export function PlayerPanel({ player, source, top, actions, showdown }: {
  player: Player; source: Player; top?: TopLineups; actions: PlayerActions;
  /** Set on an NFL Showdown slate, which adds the captain choice. */
  showdown?: { otherCaptain: string | null };
}) {
  const edited = isEdited(player, source);
  const count = top?.appearances.get(player.id);
  const locked = Boolean(player.locked || player.captain);
  return <div className="nba-panel" role="group" aria-label={`Edit ${player.name}`}>
    {showdown && <CaptainNumbers player={player} />}
    <div className="nba-panel-projection">
      <span>Projection<small>{edited && Number.isFinite(source.projection) ? `was ${editText(source.projection)}` : edited ? "your own" : "from source"}</small></span>
      <ProjectionStepper player={player} onProject={(projection) => actions.project(player.id, projection)} />
    </div>
    <div className={`nba-panel-toggles${showdown ? " three" : ""}`}>
      <button type="button" data-focus="lock" aria-pressed={locked} onClick={() => actions.lock(player.id)}><Lock size={17} aria-hidden="true" />{locked ? "Locked" : "Lock"}</button>
      {showdown && <button type="button" aria-pressed={Boolean(player.captain)} disabled={!player.captainValue} onClick={() => actions.captain(player.id)}><CircleC size={17} aria-hidden="true" />Captain</button>}
      <button type="button" aria-pressed={player.excluded} onClick={() => actions.exclude(player.id)}><Ban size={17} aria-hidden="true" />{player.excluded ? "Excluded" : "Exclude"}</button>
    </div>
    {top && count ? <p title={TOP_NOTE}>{topLabel(count, top.count)}</p> : null}
    {showdown && <p>{captainNote(player, showdown.otherCaptain)}</p>}
    {(edited || locked || player.excluded) && <button type="button" className="nba-link" onClick={() => actions.undo(player.id)}>Undo changes</button>}
  </div>;
}
