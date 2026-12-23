import { describe, expect, it } from "vitest";
import seed from "../fixtures/synthetic-slate.json";
import syntheticSnapshot from "../fixtures/synthetic-example-snapshot.json";
import etrGoldenSnapshot from "../fixtures/etr-golden-snapshot.json";
import { parseSnapshot } from "./snapshot";

function exampleSnapshot() {
  const players = seed.map((player) => ({ ...player, locked: false, excluded: false }));
  const find = (name: string) => players.find((player) => player.name === name)!;
  const picks = [
    ["Austin Reaves", "PG"], ["Cam Thomas", "SG"], ["OG Anunoby", "SF"], ["Naz Reid", "PF"],
    ["Daniel Gafford", "C"], ["Coby White", "G"], ["Jabari Smith Jr.", "F"], ["Walker Kessler", "UTIL"],
  ].map(([name, slot]) => ({ playerId: find(name).id, slot }));
  const selected = picks.map((pick) => find(seed.find((player) => player.id === pick.playerId)!.name));
  return {
    schemaVersion: 1,
    snapshotId: "synthetic-example-2026-10-28",
    slate: { name: "Practice slate", date: "2026-10-28T00:00:00Z", site: "DraftKings", contestType: "Classic", salaryCap: 50000 },
    source: { name: "Synthetic fixture", updatedAt: "2026-10-28T00:00:00Z" },
    capturedAt: "2026-10-28T00:00:00Z",
    metric: "Synthetic example projection",
    players: seed,
    recommendation: { picks, salary: selected.reduce((sum, player) => sum + player.salary, 0), points: selected.reduce((sum, player) => sum + player.projection, 0) },
  };
}

describe("saved snapshot contract", () => {
  it("accepts a complete explicitly synthetic recommendation and matching pool", () => {
    const result = parseSnapshot(exampleSnapshot());
    expect(result.recommendation.picks).toHaveLength(8);
    expect(result.recommendation.salary).toBe(50000);
  });

  it("loads the UI's labeled synthetic example fixture without treating its sentinel time as freshness", () => {
    const result = parseSnapshot(syntheticSnapshot);
    expect(result.snapshotId).toBe("synthetic-practice-example");
    expect(result.recommendation.points).toBeCloseTo(254.3, 6);
  });

  it("accepts the pipeline builder's golden ETR snapshot (tests/test_browser_snapshot_golden.py)", () => {
    const result = parseSnapshot(etrGoldenSnapshot);
    expect(result.snapshotId).toBe("draftkings-classic-nba-main-2026-12-04");
    expect(result.source).toEqual({ name: "ETR", updatedAt: "2026-12-04T19:05:00Z" });
    expect(result.players.some((player) => player.name === "Zero Salary Reserve")).toBe(false);
    expect(result.recommendation.picks.map((pick) => [pick.player.name, pick.slot])).toEqual([
      ["OG Anunoby", "SF"], ["Jabari Smith Jr.", "F"], ["Naz Reid", "PF"], ["Daniel Gafford", "C"],
      ["Austin Reaves", "PG"], ["Walker Kessler", "UTIL"], ["Coby White", "G"], ["Cam Thomas", "SG"],
    ]);
    expect(result.recommendation.points).toBeCloseTo(254.3, 6);
    expect(result.recommendation.salary).toBe(50000);
  });

  it("keeps optional ownership, including 0, and accepts players without it", () => {
    const snapshot = exampleSnapshot();
    Object.assign(snapshot.players[0], { ownership: 57.8 });
    Object.assign(snapshot.players[1], { ownership: 0 });
    const result = parseSnapshot(snapshot);
    expect(result.players.map((player) => player.ownership).slice(0, 3)).toEqual([57.8, 0, undefined]);
  });

  it.each([["a string", "12"], ["negative", -1], ["over 100", 100.5], ["not finite", null]])("rejects ownership that is %s", (_label, ownership) => {
    const snapshot = exampleSnapshot();
    snapshot.players = snapshot.players.map((player, index) => index === 0 ? { ...player, ownership } : player);
    expect(() => parseSnapshot(snapshot)).toThrow(/ownership/i);
  });

  it.each([
    ["duplicate player", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.players = [...snapshot.players, snapshot.players[0]]; }],
    ["missing pool player", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.players = snapshot.players.slice(0, -1); }],
    ["duplicate slot", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.recommendation.picks[1].slot = "PG"; }],
    ["mismatched totals", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.recommendation.points += 2; }],
    ["invalid timestamp", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.source.updatedAt = "today"; }],
    ["unsupported salary cap", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.slate.salaryCap = 40000; }],
    ["unsupported contest type", (snapshot: ReturnType<typeof exampleSnapshot>) => { snapshot.slate.contestType = "Showdown"; }],
  ])("rejects %s", (_label, change) => {
    const snapshot = exampleSnapshot();
    change(snapshot);
    expect(() => parseSnapshot(snapshot)).toThrow();
  });

  describe("top lineups", () => {
    const withTop = (topLineups: unknown) => ({ ...exampleSnapshot(), topLineups });
    const firstId = seed[0].id;

    it("keeps the count and each player's appearances", () => {
      const result = parseSnapshot(withTop({ count: 4, appearances: { [firstId]: 4, [seed[1].id]: 1 } }));
      expect(result.topLineups?.count).toBe(4);
      expect(result.topLineups?.appearances.get(firstId)).toBe(4);
      expect(result.topLineups?.appearances.get(seed[1].id)).toBe(1);
    });

    it("loads an older snapshot without the data, with no top lineups", () => {
      expect(parseSnapshot(exampleSnapshot()).topLineups).toBeUndefined();
    });

    it.each([
      ["a count above the total", { count: 3, appearances: { [firstId]: 4 } }, /top lineups.*count/i],
      ["a negative count", { count: 3, appearances: { [firstId]: -1 } }, /top lineups.*count/i],
      ["a fractional count", { count: 3, appearances: { [firstId]: 1.5 } }, /top lineups.*count/i],
      ["a zero total", { count: 0, appearances: {} }, /top lineups.*total/i],
      ["a fractional total", { count: 2.5, appearances: {} }, /top lineups.*total/i],
      ["an unknown player ID", { count: 3, appearances: { nobody: 1 } }, /top lineups.*nobody/i],
      ["a non-object", "5/5", /top lineups/i],
    ])("rejects %s", (_label, topLineups, message) => {
      expect(() => parseSnapshot(withTop(topLineups))).toThrow(message);
    });
  });
});

describe("synthetic example top lineups", () => {
  it("carries made-up counts so the marks show in development and screenshots", () => {
    const result = parseSnapshot(syntheticSnapshot);
    expect(result.topLineups?.count).toBe(5);
    expect(result.topLineups?.appearances.get("p22")).toBe(5);
  });
});

describe("the synthetic example's top lineups", () => {
  it("add up to whole lineups, as the pipeline's would", () => {
    const { topLineups } = parseSnapshot(syntheticSnapshot);
    const total = [...topLineups!.appearances.values()].reduce((sum, n) => sum + n, 0);
    expect(total).toBe(topLineups!.count * 8);
  });
});
