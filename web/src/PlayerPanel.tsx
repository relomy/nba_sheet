import { useState } from "react";
import { Ban, Lock, Star } from "lucide-react";
import { shortMoney, type Player } from "./model";
import { editText, isEdited, nextHalfPoint, parseProjection } from "./nba";
import { TOP_NOTE } from "./NbaPlayer";
import type { TopLineups } from "./snapshot";
import type { PlayerActions } from "./useLineupSession";
import "./panel.css";

/** Which row is open, and what its panel can do. */
export type RowEditor = { open: string | null; onOpen: (id: string | null) => void; actions: PlayerActions };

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

/** A Showdown player's numbers in the captain slot, from the data, or why there are none. */
function CaptainNumbers({ player }: { player: Player }) {
  const value = player.captainValue;
  if (!value || !Number.isFinite(value.salary) || !Number.isFinite(value.projection)) return <p>ETR sent no captain numbers, so this player can only be FLEX.</p>;
  return <p>As captain <b>{shortMoney(value.salary)}</b>, <b>{value.projection.toFixed(1)} pts</b></p>;
}

export function PlayerPanel({ player, source, top, actions, unedited, showdown }: {
  player: Player; source: Player; top?: TopLineups; actions: PlayerActions;
  /** Where an untouched projection comes from. */
  unedited: string;
  /** Set on an NFL Showdown slate, which adds the captain choice. */
  showdown?: boolean;
}) {
  const edited = isEdited(player, source);
  const count = top?.appearances.get(player.id);
  const locked = Boolean(player.locked || player.captain);
  return <div className="nba-panel" role="group" aria-label={`Edit ${player.name}`}>
    <div className="nba-panel-projection">
      <p>Projection<small>
        <span>{edited ? (Number.isFinite(source.projection) ? `was ${editText(source.projection)}` : "your own") : unedited}</span>
        {(edited || locked || player.excluded) && <> · <button type="button" onClick={() => actions.undo(player.id)}>Undo changes</button></>}
      </small></p>
      <ProjectionStepper player={player} onProject={(projection) => actions.project(player.id, projection)} />
    </div>
    <div className="nba-panel-toggles">
      <button type="button" data-focus="lock" aria-pressed={locked} onClick={() => actions.lock(player.id)}><Lock size={14} strokeWidth={2.6} aria-hidden="true" />{locked ? "Locked" : "Lock"}</button>
      {showdown && <button type="button" aria-pressed={Boolean(player.captain)} disabled={!player.captainValue} onClick={() => actions.captain(player.id)}><Star size={15} strokeWidth={2.2} aria-hidden="true" />Captain</button>}
      <button type="button" aria-pressed={player.excluded} onClick={() => actions.exclude(player.id)}><Ban size={14} strokeWidth={2.4} aria-hidden="true" />{player.excluded ? "Excluded" : "Exclude"}</button>
    </div>
    {showdown ? <CaptainNumbers player={player} />
      : top && count ? <p title={TOP_NOTE}>In {count} of the top {top.count} lineups</p> : null}
  </div>;
}
