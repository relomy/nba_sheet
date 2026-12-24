import { describe, expect, it } from "vitest";
import { updatePlayer, type Player } from "./model";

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
});
