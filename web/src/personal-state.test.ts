import { describe, expect, it } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { restorePersonalState, savePersonalState, stateKey } from "./personal-state";
import { parseSnapshot, snapshotVersion } from "./snapshot";

class MemoryStorage {
  values = new Map<string, string>();
  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
}

describe("snapshot scoped personal edits", () => {
  it("saves and restores projections, locks, and exclusions under one source version", () => {
    const snapshot = parseSnapshot(example);
    const storage = new MemoryStorage();
    const edited = restorePersonalState(snapshot, storage);
    edited[0].projection = 50;
    edited[1].locked = true;
    edited[2].excluded = true;
    savePersonalState(snapshot, edited, storage);

    const restored = restorePersonalState(snapshot, storage);
    expect(restored.map(({ projection, locked, excluded }) => ({ projection, locked, excluded }))).toEqual(
      edited.map(({ projection, locked, excluded }) => ({ projection, locked, excluded })),
    );
    expect(stateKey(snapshot)).toContain(encodeURIComponent(snapshotVersion(snapshot)));
  });

  it("does not carry edits into a new snapshot version", () => {
    const snapshot = parseSnapshot(example);
    const storage = new MemoryStorage();
    const edited = restorePersonalState(snapshot, storage);
    edited[0].projection = 999;
    savePersonalState(snapshot, edited, storage);
    const newer = parseSnapshot({ ...example, capturedAt: "2000-01-02T00:00:00.000Z" });

    expect(restorePersonalState(newer, storage)[0].projection).toBe(snapshot.players[0].projection);
  });
});
