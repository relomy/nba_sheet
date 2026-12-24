import { describe, expect, it } from "vitest";
import type { LineupPick, Player, Slot } from "./model";
import { arrangeSlots, barState, compareText, editText, nextHalfPoint, parseProjection, sortPlayers } from "./nba";

const player = (id: string, overrides: Partial<Player> = {}): Player =>
  ({ id, name: `Player ${id}`, team: "BOS", positions: ["PG"], salary: 5000, projection: 30, minutes: 30, locked: false, excluded: false, ...overrides });

describe("the change bar", () => {
  const changes = (entries: [string, number][]) => new Map(entries);

  it("counts what is not solved yet", () => {
    expect(barState(changes([]), null)).toBeNull();
    expect(barState(changes([["l:1", 1]]), null)).toEqual({ text: "1 change", canOptimize: true });
    expect(barState(changes([["e:1", 31], ["x:2", 1]]), changes([["e:1", 30]]))).toEqual({ text: "2 changes since your last optimize", canOptimize: true });
  });

  it("says when everything solved with has been undone, and nothing when nothing differs", () => {
    expect(barState(changes([]), changes([["x:2", 1]]))).toEqual({ text: "All changes undone", canOptimize: false });
    expect(barState(changes([]), changes([]))).toBeNull();
    expect(barState(changes([["x:2", 1]]), changes([["x:2", 1]]))).toBeNull();
  });
});

describe("half-point steps", () => {
  it.each([[32.7, 33, 32.5], [33, 33.5, 32.5], [32.68, 33, 32.5], [0.2, 0.5, 0], [0, 0.5, 0]])("moves %s up to %s and down to %s", (value, up, down) => {
    expect(nextHalfPoint(value, 1)).toBe(up);
    expect(nextHalfPoint(value, -1)).toBe(down);
  });

  it("reads typed values exactly, and rejects anything else", () => {
    expect([parseProjection("32.75"), parseProjection("33,5"), parseProjection("33."), parseProjection(".5")]).toEqual([32.75, 33.5, 33, 0.5]);
    expect([parseProjection(""), parseProjection("-1"), parseProjection("1e3"), parseProjection("abc")]).toEqual([null, null, null, null]);
    expect([editText(33), editText(32.75)]).toEqual(["33.0", "32.75"]);
  });
});

describe("comparing lineups", () => {
  const lineup = (...projections: [string, number][]): LineupPick[] => projections.map(([id, projection]) => ({ slot: "UTIL", player: player(id, { projection }) }));

  it("describes the difference as the two displayed totals show it", () => {
    expect(compareText(lineup(["1", 20]), lineup(["1", 20]), false)).toBe("Mine is the same eight players as Built-in.");
    expect(compareText(lineup(["2", 21.5]), lineup(["1", 20]), false)).toBe("Mine is 1.5 points higher.");
    expect(compareText(lineup(["2", 18]), lineup(["1", 20]), true)).toBe("Mine is 2.0 points lower, using your projections.");
    expect(compareText(lineup(["2", 20.01]), lineup(["1", 20]), false)).toBe("Mine and Built-in score the same.");
  });
});

describe("seating a solved lineup", () => {
  const positions: Record<string, string[]> = { pg: ["PG"], sg: ["SG"], sf: ["SF"], pf: ["PF"], c: ["C"], g: ["PG", "SG"], f: ["SF", "PF"], u: ["C"] };
  const seat = (ids: [string, Slot][]) => ids.map(([id, slot]) => ({ slot, player: player(id, { positions: positions[id] }) }));
  const shown = (picks: LineupPick[]) => picks.map(({ slot, player: { id } }) => `${slot}:${id}`);

  it("keeps players in the slots they already had, in roster order", () => {
    const builtIn = seat([["g", "PG"], ["sg", "SG"], ["sf", "SF"], ["pf", "PF"], ["c", "C"], ["pg", "G"], ["f", "F"], ["u", "UTIL"]]);
    const solved = seat([["u", "C"], ["c", "UTIL"], ["pg", "PG"], ["g", "G"], ["sg", "SG"], ["f", "SF"], ["sf", "F"], ["pf", "PF"]]);

    expect(shown(arrangeSlots(solved, builtIn))).toEqual(["PG:g", "SG:sg", "SF:sf", "PF:pf", "C:c", "G:pg", "F:f", "UTIL:u"]);
  });
});

describe("sorting", () => {
  const pool = [player("1", { name: "Bea", salary: 0 }), player("2", { name: "ann", ownership: 3 }), player("3", { name: "Cy", ownership: 9 })];
  const ids = (players: Player[]) => players.map(({ id }) => id);

  it("sorts names case-insensitively and leaves missing values last either way", () => {
    expect(ids(sortPlayers(pool, "name", "asc"))).toEqual(["2", "1", "3"]);
    expect(ids(sortPlayers(pool, "ownership", "desc"))).toEqual(["3", "2", "1"]);
    expect(ids(sortPlayers(pool, "ownership", "asc"))).toEqual(["2", "3", "1"]);
    expect(ids(sortPlayers(pool, "value", "asc")).at(-1)).toBe("1");
  });
});
