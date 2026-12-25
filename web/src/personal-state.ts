import type { Player } from "./model";
import type { SlateSnapshot } from "./snapshot";
import { snapshotVersion } from "./snapshot";

type SavedState = { version: string; players: Array<Pick<Player, "id" | "projection" | "locked" | "excluded" | "captain">> };

/** Looked up on each call, so a browser that blocks storage fails inside the callers that expect it to. */
export const storage: Pick<Storage, "getItem" | "setItem"> = {
  getItem: (key) => localStorage.getItem(key),
  setItem: (key, value) => localStorage.setItem(key, value),
};

export function stateKey(snapshot: SlateSnapshot): string {
  return `nba-sheet:personal:${encodeURIComponent(snapshotVersion(snapshot))}`;
}

/** The players with the edits saved under `key` for this version of their data. */
export function restoreEdits(source: Player[], key: string, version: string, store: Pick<Storage, "getItem">): Player[] {
  const players = source.map((player) => ({ ...player, positions: [...player.positions], locked: false, excluded: false }));
  try {
    const raw = store.getItem(key);
    if (!raw) return players;
    const saved = JSON.parse(raw) as SavedState;
    if (saved.version !== version || !Array.isArray(saved.players)) return players;
    const edits = new Map(saved.players.map((edit) => [edit.id, edit]));
    return players.map((player) => {
      const edit = edits.get(player.id);
      if (!edit) return player;
      // NFL players can lack a projection, which JSON writes as null; their lock or exclusion still holds.
      const unprojected = edit.projection === null && !Number.isFinite(player.projection);
      if (!unprojected && !(Number.isFinite(edit.projection) && edit.projection >= 0)) return player;
      const captain = Boolean(edit.captain && player.captainValue);
      return {
        ...player, projection: unprojected ? player.projection : edit.projection, locked: Boolean(edit.locked),
        excluded: Boolean(edit.excluded && !edit.locked && !captain), ...(captain ? { captain } : {}),
      };
    });
  } catch {
    return players;
  }
}

export function saveEdits(players: Player[], key: string, version: string, store: Pick<Storage, "setItem">): void {
  const state: SavedState = {
    version,
    players: players.map(({ id, projection, locked, excluded, captain }) => ({ id, projection, locked, excluded, ...(captain ? { captain } : {}) })),
  };
  store.setItem(key, JSON.stringify(state));
}

export const restorePersonalState = (snapshot: SlateSnapshot, store: Pick<Storage, "getItem">): Player[] =>
  restoreEdits(snapshot.players, stateKey(snapshot), snapshotVersion(snapshot), store);

export const savePersonalState = (snapshot: SlateSnapshot, players: Player[], store: Pick<Storage, "setItem">): void =>
  saveEdits(players, stateKey(snapshot), snapshotVersion(snapshot), store);
