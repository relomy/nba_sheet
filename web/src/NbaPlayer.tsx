import { useState } from "react";
import { Ban, Check, Lock } from "lucide-react";
import type { Player } from "./model";
import { money, shortMoney } from "./model";
import { editText, nextHalfPoint, parseProjection, valueOf } from "./nba";
import type { TopLineups } from "./snapshot";

/** What the player panel can do, all of it local to this browser. */
export type PlayerActions = {
  project: (id: string, projection: number) => void;
  lock: (id: string) => void;
  exclude: (id: string) => void;
  undo: (id: string) => void;
};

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
  if (!player.locked && !player.excluded) return null;
  return <span className="nba-mark" role="img" aria-label={player.locked ? "Locked" : "Excluded"}>
    {player.locked ? <Lock size={13} aria-hidden="true" /> : <Ban size={13} aria-hidden="true" />}
  </span>;
}

export const Positions = ({ player }: { player: Player }) => <span className="nba-positions">
  {player.positions.map((position, index) => <span key={position}>{index > 0 && "/"}<span className="sheet-pos" data-pos={position}>{position}</span></span>)}
</span>;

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
  const step = (direction: 1 | -1) => { setDraft(null); onProject(nextHalfPoint(player.projection, direction)); };
  return <div className="nba-step">
    <button type="button" onClick={() => step(-1)} aria-label="Lower projection to the next half point">−</button>
    <input type="text" inputMode="decimal" autoComplete="off" aria-label={`Projection for ${player.name}`} value={draft ?? editText(player.projection)}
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

export function PlayerPanel({ player, source, top, actions }: { player: Player; source: Player; top?: TopLineups; actions: PlayerActions }) {
  const edited = player.projection !== source.projection;
  const count = top?.appearances.get(player.id);
  return <div className="nba-panel" role="group" aria-label={`Edit ${player.name}`}>
    <div className="nba-panel-projection">
      <span>Projection<small>{edited ? `was ${editText(source.projection)}` : "from source"}</small></span>
      <ProjectionStepper player={player} onProject={(projection) => actions.project(player.id, projection)} />
    </div>
    <div className="nba-panel-toggles">
      <button type="button" data-focus="lock" aria-pressed={player.locked} onClick={() => actions.lock(player.id)}><Lock size={17} aria-hidden="true" />{player.locked ? "Locked" : "Lock"}</button>
      <button type="button" aria-pressed={player.excluded} onClick={() => actions.exclude(player.id)}><Ban size={17} aria-hidden="true" />{player.excluded ? "Excluded" : "Exclude"}</button>
    </div>
    {top && count ? <p title={TOP_NOTE}>{topLabel(count, top.count)}</p> : null}
    {(edited || player.locked || player.excluded) && <button type="button" className="nba-link" onClick={() => actions.undo(player.id)}>Undo changes</button>}
  </div>;
}
