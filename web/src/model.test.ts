import { describe, expect, it } from "vitest";
import { poolFingerprint, resetEdits, resetProjections, updatePlayer, type Player } from "./model";

const player = (id: string, overrides: Partial<Player> = {}): Player =>
  ({ id, name: `Player ${id}`, team: "BOS", positions: ["PG"], salary: 5000, projection: 30, minutes: 30, locked: false, excluded: false, ...overrides });

describe("pool edits", () => {
  it("updatePlayer changes only the matching player without mutating the pool", () => {
    const pool = [player("1"), player("2")];
    const next = updatePlayer(pool, "2", { projection: 41.5 });

    expect(next.map((p) => p.projection)).toEqual([30, 41.5]);
    expect(pool[1].projection).toBe(30);
    expect(next[0]).toBe(pool[0]);
  });

  it("resetProjections restores original projections and keeps locks and exclusions", () => {
    const original = [player("1", { projection: 30 }), player("2", { projection: 20 })];
    const edited = [player("1", { projection: 99, locked: true }), player("2", { projection: 5, excluded: true })];
    const next = resetProjections(edited, original);

    expect(next).toEqual([player("1", { projection: 30, locked: true }), player("2", { projection: 20, excluded: true })]);
  });

  it("resetEdits restores the original pool with no locks or exclusions", () => {
    const original = [player("1", { locked: true }), player("2", { excluded: true, projection: 20 })];
    const next = resetEdits(original);

    expect(next).toEqual([player("1"), player("2", { projection: 20 })]);
  });
});

describe("poolFingerprint", () => {
  it("encodes id, projection, lock and exclusion state", () => {
    expect(poolFingerprint([player("1", { locked: true }), player("2", { excluded: true, projection: 12.5 })])).toBe("1:30:1:0|2:12.5:0:1");
  });

  it("changes on projection, lock or exclusion edits but not on other fields", () => {
    const base = poolFingerprint([player("1")]);
    expect(poolFingerprint([player("1", { projection: 31 })])).not.toBe(base);
    expect(poolFingerprint([player("1", { locked: true })])).not.toBe(base);
    expect(poolFingerprint([player("1", { excluded: true })])).not.toBe(base);
    expect(poolFingerprint([player("1", { salary: 9000 })])).toBe(base);
  });
});
