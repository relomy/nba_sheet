import { describe, expect, it } from "vitest";
import { firstDirection } from "./table-parts";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { UnsupportedVersionError } from "./load-failure";
import { formatNfl, nflPositions, nflSlates, opponentText, ownershipAllZero, parseNflFile, sortNfl } from "./nfl";

describe("parseNflFile", () => {
  const thrownBy = (value: unknown) => { try { parseNflFile(value, "main"); } catch (caught) { return caught; } };

  it("calls only a file of a different version one this page can't read", () => {
    expect(thrownBy({ ...main, version: 2 })).toBeInstanceOf(UnsupportedVersionError);
    for (const value of [[], null, "text", { rows: [] }]) {
      expect(thrownBy(value)).toBeInstanceOf(Error);
      expect(thrownBy(value)).not.toBeInstanceOf(UnsupportedVersionError);
    }
  });

  it("reads the example files, keeping blanks as null and zeros as zeros", () => {
    const file = parseNflFile(main, "main");

    expect(file.timeKind).toBe("etr_updated_at");
    const runner = file.players.find((player) => player.player === "Made Up Runner")!;
    expect([runner.floor, runner.small_own]).toEqual([null, null]);
    expect(file.players.find((player) => player.player === "Zed Receiver")!.floor).toBe(0);
    expect(file.players.some((player) => String(player.player).length > 40)).toBe(true);
  });

  it("puts rows with no slate in a last, blank slate", () => {
    const players = [{ slate: "B@A" }, { slate: null }, { slate: "A@C" }, { slate: "" }];

    expect(nflSlates(players)).toEqual(["A@C", "B@A", ""]);
    expect(nflSlates([{ slate: null }])).toEqual([""]);
  });

  it("gives the Showdown example at least two slates", () => {
    const file = parseNflFile(showdown, "showdown");

    expect(file.timeKind).toBe("fetched_at");
    expect(nflSlates(file.players)).toEqual(["BUF@MIA", "KC@DEN"]);
  });

  it.each([
    ["a newer version", { ...main, version: 2 }],
    ["another source", { ...showdown }],
    ["a time that is not a time", { ...main, time: "soon" }],
    ["an unknown time kind", { ...main, time_kind: "later" }],
    ["players that are not a list", { ...main, players: {} }],
    ["a text salary", { ...main, players: [{ ...main.players[0], salary: "8800" }] }],
  ])("rejects %s", (_label, value) => {
    expect(() => parseNflFile(value, "main")).toThrow();
  });
});

describe("formatNfl", () => {
  it("shows blank as blank and zero as zero", () => {
    expect(formatNfl(null, "number")).toBe("");
    expect(formatNfl(0, "number")).toBe("0.0");
    expect(formatNfl(0, "percent")).toBe("0.0%");
  });

  it("rounds to one decimal, two for value, and shows salary in thousands", () => {
    expect(formatNfl(14.75, "number")).toBe("14.8");
    expect(formatNfl(40.25, "percent")).toBe("40.3%");
    expect(formatNfl(2, "value")).toBe("2.00");
    expect(formatNfl(8800, "money")).toBe("$8.8K");
  });
});

describe("opponentText", () => {
  it.each([["@LV", "@ LV"], ["TB", "vs TB"], [null, ""], ["", ""]])("writes %s as %s", (opponent, text) => {
    expect(opponentText(opponent)).toBe(text);
  });
});

describe("ownershipAllZero", () => {
  const zero = { total_own: 0, cpt_own: 0 };

  it("holds only when every row has exactly zero in both fields", () => {
    expect(ownershipAllZero([zero, zero])).toBe(true);
    expect(ownershipAllZero([zero, { total_own: 0, cpt_own: null }])).toBe(false);
    expect(ownershipAllZero([zero, { total_own: 0.1, cpt_own: 0 }])).toBe(false);
    expect(ownershipAllZero([])).toBe(false);
  });
});

describe("nflPositions", () => {
  it("lists the positions present in football order", () => {
    expect(nflPositions([{ position: "DST" }, { position: "WR" }, { position: null }, { position: "QB" }, { position: "WR" }])).toEqual(["QB", "WR", "DST"]);
  });
});

describe("sortNfl", () => {
  const players = [{ player: "a", floor: 2 }, { player: "b", floor: null }, { player: "c", floor: 0 }, { player: "d", floor: 5 }];

  it.each([["asc", ["c", "a", "d", "b"]], ["desc", ["d", "a", "c", "b"]]] as const)("sorts %s with blanks last", (direction, order) => {
    expect(sortNfl(players, "floor", direction).map((player) => player.player)).toEqual(order);
  });

  it("sorts text without touching the input", () => {
    expect(sortNfl(players, "player", "desc").map((player) => player.player)).toEqual(["d", "c", "b", "a"]);
    expect(players[0].player).toBe("a");
  });
});

describe("the first sort of a column", () => {
  it("is A to Z for text and highest first for numbers", () => {
    expect(["player", "position", "team", "opponent"].map(firstDirection)).toEqual(["asc", "asc", "asc", "asc"]);
    expect(["projection", "salary"].map(firstDirection)).toEqual(["desc", "desc"]);
  });
});
