import { describe, expect, it } from "vitest";
import loadHighs from "highs";
import seed from "../fixtures/synthetic-slate.json";
import { buildLp, classifySolveResult } from "./solver";
import type { Player } from "./model";

const players = seed as Player[];

describe("DraftKings model", () => {
  it("matches the Python optimizer objective on the shared synthetic slate", async () => {
    const highs = await loadHighs();
    const { lp, variables } = buildLp(players);
    const output = highs.solve(lp, { output_flag: false, presolve: "on" });
    const result = classifySolveResult(output.Status, output.Columns as Record<string, { Primal?: number }>, variables);

    expect(result.kind).toBe("success");
    if (result.kind !== "success") return;
    expect(result.result.objective).toBeCloseTo(254.3, 6);
    expect(result.result.salary).toBe(50000);
    expect(result.result.picks.map(({ slot }) => slot).sort()).toEqual(["C", "F", "G", "PF", "PG", "SF", "SG", "UTIL"].sort());
  });

  it("forces a locked player, omits exclusions, and honors projection overrides", () => {
    const changed = players.map((player) => ({ ...player }));
    const locked = changed.find((player) => player.name === "Jalen Brunson")!;
    locked.locked = true;
    const excluded = changed.find((player) => player.name === "Nikola Jokic")!;
    excluded.excluded = true;
    const bumped = changed.find((player) => player.name === "Derrick White")!;
    bumped.projection = 99;
    const { lp, variables } = buildLp(changed);

    expect(lp).toContain("player_p1:");
    expect(variables.some(({ player }) => player.id === excluded.id)).toBe(false);
    expect(variables.filter(({ player }) => player.id === bumped.id).every(({ player }) => player.projection === 99)).toBe(true);
  });

  it("solves with a positive-projection locked player", async () => {
    const highs = await loadHighs();
    const changed = players.map((player) => ({ ...player }));
    const locked = changed.find((player) => player.name === "Tyrese Maxey")!;
    locked.locked = true;
    changed.find((player) => player.name === "Nikola Jokic")!.excluded = true;
    const { lp, variables } = buildLp(changed);
    const output = highs.solve(lp, { output_flag: false, presolve: "on" });
    const result = classifySolveResult(output.Status, output.Columns as Record<string, { Primal?: number }>, variables);

    expect(result.kind).toBe("success");
    if (result.kind === "success") {
      expect(result.result.picks.some(({ player }) => player.id === locked.id)).toBe(true);
      expect(result.result.picks.some(({ player }) => player.name === "Nikola Jokic")).toBe(false);
      expect(result.result.objective).toBeCloseTo(251.6, 6);
    }
  });

  it("rejects impossible locks and surfaces infeasibility distinctly", () => {
    const lockedZero = players.map((player) => ({ ...player }));
    lockedZero[0].locked = true;
    lockedZero[0].projection = 0;
    expect(() => buildLp(lockedZero)).toThrow("positive projection");
    expect(classifySolveResult("Infeasible", undefined, []).kind).toBe("infeasible");
    expect(() => classifySolveResult("Time limit reached", undefined, [])).toThrow("Time limit");
  });
});
