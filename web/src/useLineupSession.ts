import { useEffect, useLayoutEffect, useMemo, useState } from "react";
import { updatePlayer, type LineupPick, type Player } from "./model";
import { arrangeSlots, compareText, inSlotOrder, isEdited, withCurrent } from "./nba";
import { restorePersonalState, savePersonalState } from "./personal-state";
import type { SlateSnapshot } from "./snapshot";
import { useSolver } from "./useSolver";

/** The user's edits to one player, all of them local to this browser. */
export type PlayerActions = {
  project: (id: string, projection: number) => void;
  lock: (id: string) => void;
  exclude: (id: string) => void;
  /** Back to the source projection, neither locked nor excluded. */
  undo: (id: string) => void;
};

/** What the change bar says, and whether there is anything left to optimize. */
export type ChangeBar = { text: string; canOptimize: boolean };

export type LineupSession = {
  /** The pool with the user's edits, locks and exclusions. */
  players: Player[];
  /** The same players as the snapshot has them, by ID. */
  source: ReadonlyMap<string, Player>;
  /** The published lineup in slot order, its players as currently edited. */
  builtIn: LineupPick[];
  /** The user's solved lineup, if there is one, its players as currently edited. */
  mine: LineupPick[] | null;
  /** How Mine compares with Built-in; empty without Mine. */
  comparison: string;
  /** Null when nothing differs from what Mine was solved with, or from the source without Mine. */
  changeBar: ChangeBar | null;
  /** Whether anything differs from the source. */
  hasChanges: boolean;
  solving: boolean;
  /** Why the last solve gave no lineup; empty otherwise. */
  failure: string;
  /** Like reset, an edit cancels a running solve and clears a failure. */
  actions: PlayerActions;
  optimize: () => void;
  cancel: () => void;
  /** Undoes every edit, lock and exclusion, and discards Mine. */
  reset: () => void;
};

/** Every choice the user has made that a solve depends on, keyed by kind and player ID: edits, locks and exclusions. */
type Changes = ReadonlyMap<string, number>;

function changesOf(players: Player[], source: ReadonlyMap<string, Player>): Changes {
  return new Map(players.flatMap((player): [string, number][] => [
    ...(isEdited(player, source.get(player.id)!) ? [[`e:${player.id}`, player.projection] as [string, number]] : []),
    ...(player.locked ? [[`l:${player.id}`, 1] as [string, number]] : []),
    ...(player.excluded ? [[`x:${player.id}`, 1] as [string, number]] : []),
  ]));
}

const hasEdits = (changes: Changes) => [...changes.keys()].some((key) => key.startsWith("e:"));

function barState(now: Changes, solved: Changes | null): ChangeBar | null {
  const plural = (count: number, kind = "") => `${count} ${kind}change${count === 1 ? "" : "s"}`;
  if (!solved) return now.size ? { text: plural(now.size), canOptimize: true } : null;
  const unsolved = [...new Set([...now.keys(), ...solved.keys()])].filter((key) => now.get(key) !== solved.get(key)).length;
  if (!unsolved) return null;
  return now.size ? { text: plural(unsolved, "new "), canOptimize: true } : { text: "All changes undone", canOptimize: false };
}

/** Looked up on each call, so a browser that blocks storage fails inside the callers that expect it to. */
const storage: Pick<Storage, "getItem" | "setItem"> = {
  getItem: (key) => localStorage.getItem(key),
  setItem: (key, value) => localStorage.setItem(key, value),
};

/** Everything that belongs to one snapshot, held together so no part can outlive it. */
type Pool = { snapshot: SlateSnapshot | null; players: Player[]; mine: { picks: LineupPick[]; solved: Changes } | null };

const openPool = (snapshot: SlateSnapshot | null): Pool =>
  ({ snapshot, players: snapshot ? restorePersonalState(snapshot, storage) : [], mine: null });

/**
 * A user's custom lineup for the snapshot on screen: their edits, saved in this browser, and the lineup solved from them.
 * A different snapshot object starts over from that snapshot's saved edits, even if it reuses the last one's version.
 */
export function useLineupSession(snapshot: SlateSnapshot | null, { onSolved, createWorker }: {
  /** A solve succeeded and Mine now holds its lineup. */
  onSolved: () => void;
  createWorker?: () => Worker;
}): LineupSession {
  const [held, setHeld] = useState(() => openPool(snapshot));
  let pool = held;
  // Replaced while rendering, so the last snapshot's players are never rendered or saved against this one.
  if (held.snapshot !== snapshot) {
    pool = openPool(snapshot);
    setHeld(pool);
  }
  const { players, mine } = pool;
  /** Ignored once the pool belongs to another snapshot. */
  const update = (next: (pool: Pool) => Partial<Pool>) =>
    setHeld((latest) => (latest.snapshot === snapshot ? { ...latest, ...next(latest) } : latest));

  useEffect(() => {
    if (!pool.snapshot) return;
    try { savePersonalState(pool.snapshot, pool.players, storage); } catch { /* Browser privacy settings may disable local storage. */ }
  }, [pool.snapshot, pool.players]);

  const source = useMemo(() => new Map((snapshot?.players ?? []).map((player) => [player.id, player])), [snapshot]);
  const byId = useMemo(() => new Map(players.map((player) => [player.id, player])), [players]);
  const recommended = useMemo(() => inSlotOrder(snapshot?.recommendation.picks ?? []), [snapshot]);
  const changes = changesOf(players, source);
  const builtIn = withCurrent(recommended, byId);
  const minePicks = mine && withCurrent(mine.picks, byId);

  const solver = useSolver(players, {
    createWorker,
    onSolved: (picks) => {
      update(() => ({ mine: { picks: arrangeSlots(picks, recommended), solved: changes } }));
      onSolved();
    },
  });
  const { cancel } = solver;
  // A layout effect, so no reply can arrive between a new snapshot's render and the cancel.
  useLayoutEffect(() => cancel, [snapshot, cancel]);

  const change = (next: (players: Player[]) => Player[]) => {
    // A solve in flight, or a failure, was about the pool as it was.
    cancel();
    update((latest) => ({ players: next(latest.players) }));
  };
  const patch = (id: string, fields: (player: Player) => Partial<Player>) =>
    change((current) => updatePlayer(current, id, fields(current.find((player) => player.id === id)!)));
  const restored = (player: Player) => ({ projection: source.get(player.id)!.projection, locked: false, excluded: false });

  return {
    players,
    source,
    builtIn,
    mine: minePicks,
    comparison: minePicks ? compareText(minePicks, builtIn, hasEdits(changes)) : "",
    changeBar: barState(changes, mine?.solved ?? null),
    hasChanges: changes.size > 0,
    solving: solver.status === "solving",
    failure: solver.status === "infeasible" || solver.status === "error" ? solver.message! : "",
    actions: {
      project: (id, projection) => patch(id, () => ({ projection })),
      lock: (id) => patch(id, (player) => ({ locked: !player.locked, excluded: false })),
      exclude: (id) => patch(id, (player) => ({ excluded: !player.excluded, locked: false })),
      undo: (id) => patch(id, restored),
    },
    optimize: solver.solve,
    cancel,
    reset: () => {
      change((current) => current.map((player) => ({ ...player, ...restored(player) })));
      update(() => ({ mine: null }));
    },
  };
}
