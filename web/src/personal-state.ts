import type { Player } from "./model";
import type { SlateSnapshot } from "./snapshot";
import { snapshotVersion } from "./snapshot";

type SavedState = { version: string; players: Array<Pick<Player, "id" | "projection" | "locked" | "excluded">> };

export function stateKey(snapshot: SlateSnapshot): string {
  return `nba-sheet:personal:${encodeURIComponent(snapshotVersion(snapshot))}`;
}

export function restorePersonalState(snapshot: SlateSnapshot, storage: Pick<Storage, "getItem">): Player[] {
  const players = snapshot.players.map((player) => ({ ...player, positions: [...player.positions], locked: false, excluded: false }));
  try {
    const raw = storage.getItem(stateKey(snapshot));
    if (!raw) return players;
    const saved = JSON.parse(raw) as SavedState;
    if (saved.version !== snapshotVersion(snapshot) || !Array.isArray(saved.players)) return players;
    const edits = new Map(saved.players.map((edit) => [edit.id, edit]));
    return players.map((player) => {
      const edit = edits.get(player.id);
      return edit && Number.isFinite(edit.projection) && edit.projection >= 0
        ? { ...player, projection: edit.projection, locked: Boolean(edit.locked), excluded: Boolean(edit.excluded && !edit.locked) }
        : player;
    });
  } catch {
    return players;
  }
}

export function savePersonalState(snapshot: SlateSnapshot, players: Player[], storage: Pick<Storage, "setItem">): void {
  const state: SavedState = {
    version: snapshotVersion(snapshot),
    players: players.map(({ id, projection, locked, excluded }) => ({ id, projection, locked, excluded })),
  };
  storage.setItem(stateKey(snapshot), JSON.stringify(state));
}
