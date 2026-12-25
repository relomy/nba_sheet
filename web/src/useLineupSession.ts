import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { ContestId } from "./contests";
import { updatePlayer, type LineupPick, type Player } from "./model";
import { arrangeSlots, compareText, inSlotOrder, isEdited, withCurrent } from "./nba";
import { restorePersonalState, savePersonalState, storage } from "./personal-state";
import type { SlateSnapshot } from "./snapshot";
import { useSolver } from "./useSolver";

/** The user's edits to one player, all of them local to this browser. */
export type PlayerActions = {
  project: (id: string, projection: number) => void;
  lock: (id: string) => void;
  exclude: (id: string) => void;
  /** NFL Showdown: makes the player my captain, moving it from any other, or takes the captaincy back. */
  captain: (id: string) => void;
  /** Back to the source projection, neither locked, captain nor excluded. */
  undo: (id: string) => void;
};

/** What the change bar says, and whether there is anything left to optimize. */
export type ChangeBar = { text: string; canOptimize: boolean };

/**
 * One slate's players and how its contest treats them. A new object is a new pool: the session starts over from
 * the edits saved for it.
 */
export type LineupPool = {
  contest?: ContestId;
  /** The players as published. */
  source: Player[];
  /** The players with the edits saved for them in this browser. */
  restore: () => Player[];
  save: (players: Player[]) => void;
  /** Which of a solved lineup's players sits in which slot, staying close to `preferred`. */
  arrange: (picks: LineupPick[], preferred: LineupPick[]) => LineupPick[];
  /** Whatever follows from a player's edited values. */
  derive?: (player: Player, source: Player) => Player;
  /** The pick with the salary and projection its player brings to that slot. */
  seat?: (pick: LineupPick) => LineupPick;
};

export type LineupSession = {
  /** The pool with the user's edits, locks and exclusions. */
  players: Player[];
  /** The same players as the snapshot has them, by ID. */
  source: ReadonlyMap<string, Player>;
  /** The built-in lineup in slot order, its players as currently edited; empty until there is one. */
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
    // A captain is locked too, and counts as one change.
    ...(player.locked || player.captain ? [[`l:${player.id}`, player.captain ? 2 : 1] as [string, number]] : []),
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

/** Everything that belongs to one pool, held together so no part can outlive it. */
type Held = { pool: LineupPool | null; players: Player[]; mine: { picks: LineupPick[]; solved: Changes } | null };

const openPool = (pool: LineupPool | null): Held => ({ pool, players: pool?.restore() ?? [], mine: null });

/**
 * A user's custom lineup for the pool on screen: their edits, saved in this browser, and the lineup solved from them.
 * A different pool object starts over from that pool's saved edits, even if it holds the same players.
 */
export function useLineup(pool: LineupPool | null, builtInPicks: LineupPick[], { onSolved, createWorker }: {
  /** A solve succeeded and Mine now holds its lineup. */
  onSolved: () => void;
  createWorker?: () => Worker;
}): LineupSession {
  const [stored, setStored] = useState(() => openPool(pool));
  let held = stored;
  // Replaced while rendering, so the last pool's players are never rendered or saved against this one.
  if (stored.pool !== pool) {
    held = openPool(pool);
    setStored(held);
  }
  const { mine } = held;
  /** Ignored once the session belongs to another pool. */
  const update = (next: (held: Held) => Partial<Held>) =>
    setStored((latest) => (latest.pool === pool ? { ...latest, ...next(latest) } : latest));

  useEffect(() => {
    if (!held.pool) return;
    try { held.pool.save(held.players); } catch { /* Browser privacy settings may disable local storage. */ }
  }, [held.pool, held.players]);

  const source = useMemo(() => new Map((pool?.source ?? []).map((player) => [player.id, player])), [pool]);
  const players = useMemo(() => (pool?.derive ? held.players.map((player) => pool.derive!(player, source.get(player.id)!)) : held.players), [pool, source, held.players]);
  const byId = useMemo(() => new Map(players.map((player) => [player.id, player])), [players]);
  const changes = changesOf(players, source);
  const shown = (picks: LineupPick[]) => {
    const current = withCurrent(picks, byId);
    return pool?.seat ? current.map(pool.seat) : current;
  };
  const builtIn = shown(builtInPicks);
  const minePicks = mine && shown(mine.picks);
  /** Read when a reply arrives: the built-in lineup may have arrived since the solve began. */
  const preferred = useRef(builtInPicks);
  preferred.current = builtInPicks;

  const solver = useSolver(players, {
    contest: pool?.contest,
    createWorker,
    onSolved: (picks) => {
      update(() => ({ mine: { picks: pool!.arrange(picks, preferred.current), solved: changes } }));
      onSolved();
    },
  });
  const { cancel } = solver;
  // A layout effect, so no reply can arrive between a new pool's render and the cancel.
  useLayoutEffect(() => cancel, [pool, cancel]);

  const change = (next: (players: Player[]) => Player[]) => {
    // A solve in flight, or a failure, was about the pool as it was.
    cancel();
    update((latest) => ({ players: next(latest.players) }));
  };
  const patch = (id: string, fields: (player: Player) => Partial<Player>) =>
    change((current) => updatePlayer(current, id, fields(current.find((player) => player.id === id)!)));
  /** Only a player who can be captain carries the field. */
  const uncaptained = (player: Player) => (player.captainValue ? { captain: false } : {});
  const restored = (player: Player) => ({ projection: source.get(player.id)!.projection, locked: false, excluded: false, ...uncaptained(player) });

  return {
    players,
    source,
    builtIn,
    mine: minePicks,
    comparison: minePicks && builtIn.length ? compareText(minePicks, builtIn, hasEdits(changes)) : "",
    changeBar: barState(changes, mine?.solved ?? null),
    hasChanges: changes.size > 0,
    solving: solver.status === "solving",
    failure: solver.status === "infeasible" || solver.status === "error" ? solver.message! : "",
    actions: {
      project: (id, projection) => patch(id, () => ({ projection })),
      lock: (id) => patch(id, (player) => ({ locked: !(player.locked || player.captain), excluded: false, ...uncaptained(player) })),
      exclude: (id) => patch(id, (player) => ({ excluded: !player.excluded, locked: false, ...uncaptained(player) })),
      captain: (id) => change((current) => {
        const chosen = current.find((player) => player.id === id)!;
        if (!chosen.captainValue) return current;
        const on = !chosen.captain;
        return current.map((player) => (player.id === id ? { ...player, captain: on, excluded: false }
          : on && player.captain ? { ...player, captain: false } : player));
      }),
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

const nbaPool = (snapshot: SlateSnapshot): LineupPool => ({
  source: snapshot.players,
  restore: () => restorePersonalState(snapshot, storage),
  save: (players) => savePersonalState(snapshot, players, storage),
  arrange: arrangeSlots,
});

/** The NBA custom lineup for a snapshot, whose recommendation is its built-in lineup. */
export function useLineupSession(snapshot: SlateSnapshot | null, options: Parameters<typeof useLineup>[2]): LineupSession {
  const pool = useMemo(() => snapshot && nbaPool(snapshot), [snapshot]);
  const recommended = useMemo(() => inSlotOrder(snapshot?.recommendation.picks ?? []), [snapshot]);
  return useLineup(pool, recommended, options);
}
