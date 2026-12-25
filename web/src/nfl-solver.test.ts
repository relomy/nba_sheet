import { describe, expect, it } from "vitest";
import loadHighs from "highs";
import { CONTESTS } from "./contests";
import type { Player } from "./model";
import { solveLineup } from "./solver";

const highs = await loadHighs();
type NflContest = "nfl-main" | "nfl-showdown";

const solve = (players: Player[], id: NflContest) => {
  const contest = CONTESTS[id];
  return solveLineup(players, (lp) => highs.solve(lp, { output_flag: false, presolve: "on", ...contest.highs }), console.warn, contest);
};
const lineup = (players: Player[], id: NflContest) => {
  const outcome = solve(players, id);
  if (outcome.kind !== "success") throw new Error(outcome.detail);
  const { picks, objective, salary } = outcome.result;
  return {
    objective, salary,
    ids: picks.map(({ player }) => player.id).sort(),
    captain: picks.find(({ slot }) => slot === "CPT")?.player.id,
    slots: picks.map(({ slot }) => slot).sort(),
    seats: picks.map(({ player, slot }) => `${slot} ${player.id} ${player.positions[0]}`).sort(),
  };
};

const player = (id: string, position: string, projection: number, salary: number, team = "AAA", game = "AAA@BBB"): Player =>
  ({ id, name: id, team, positions: [position], salary, projection, minutes: 0, locked: false, excluded: false, game });
/** The player with ETR's usual captain numbers: one and a half times both. */
const captainable = (base: Player): Player => ({ ...base, captainValue: { salary: base.salary * 1.5, projection: base.projection * 1.5 } });
const withPlayer = (players: Player[], id: string, fields: Partial<Player>) => players.map((each) => (each.id === id ? { ...each, ...fields } : each));

const main: Player[] = [
  player("qb1", "QB", 22, 7000), player("qb2", "QB", 18, 6000),
  player("rb1", "RB", 20, 7000), player("rb2", "RB", 17, 6000), player("rb3", "RB", 12, 5000, "CCC", "CCC@DDD"),
  player("wr1", "WR", 19, 7000), player("wr2", "WR", 16, 6000), player("wr3", "WR", 14, 5000), player("wr4", "WR", 13, 4000),
  player("te1", "TE", 11, 4000), player("te2", "TE", 6, 3000),
  player("dst1", "DST", 9, 3000), player("dst2", "DST", 5, 2000),
];

const showdown: Player[] = [
  player("qa", "QB", 24, 10000), player("ra", "RB", 18, 8000), player("wa", "WR", 15, 7000), player("ta", "TE", 8, 4000),
  player("ka", "K", 7, 3600), player("da", "DST", 6, 3000),
  player("qb", "QB", 20, 9600, "BBB"), player("rb", "RB", 12, 6400, "BBB"), player("wb", "WR", 11, 6000, "BBB"),
].map(captainable);

describe("NFL Main", () => {
  it("fills the nine classic slots with the highest legal projection", () => {
    const best = lineup(main, "nfl-main");

    expect(best.slots).toEqual(["DST", "FLEX", "QB", "RB", "RB", "TE", "WR", "WR", "WR"]);
    expect(best.salary).toBeLessThanOrEqual(50000);
    // The cheaper quarterback pays for the third running back to come from a second game.
    expect(best.ids).toContain("qb1");
    expect(best.ids).toEqual(expect.arrayContaining(["rb3"]));
  });

  it("uses a locked player and leaves out an excluded one", () => {
    expect(lineup(withPlayer(main, "te2", { locked: true }), "nfl-main").ids).toContain("te2");
    expect(lineup(withPlayer(main, "rb1", { excluded: true }), "nfl-main").ids).not.toContain("rb1");
  });

  it("says when no lineup is legal", () => {
    expect(solve(withPlayer(withPlayer(main, "dst1", { excluded: true }), "dst2", { excluded: true }), "nfl-main"))
      .toEqual({ kind: "infeasible", detail: "No legal lineup fits these locks and exclusions." });
  });

  it("needs players from two games", () => {
    expect(solve(main.map((each) => ({ ...each, game: "AAA@BBB" })), "nfl-main").kind).toBe("infeasible");
  });

  it("never fills a slot with a player missing its salary or projection", () => {
    const broken = [...main, player("free", "WR", 40, Number.NaN), player("blank", "WR", Number.NaN, 3000), player("nogame", "WR", 40, 3000, "EEE", "")];

    expect(lineup(broken, "nfl-main")).toEqual(lineup(main, "nfl-main"));
  });
});

describe("NFL Showdown", () => {
  it("fills a captain and five flex from both teams, counting the captain's own salary and projection", () => {
    const best = lineup(showdown, "nfl-showdown");
    const chosen = best.ids.map((id) => showdown.find((each) => each.id === id)!);
    const captain = chosen.find((each) => each.id === best.captain)!;

    expect(best.slots).toEqual(["CPT", "FLEX", "FLEX", "FLEX", "FLEX", "FLEX"]);
    expect(best.salary).toBe(chosen.reduce((sum, each) => sum + each.salary, 0) + captain.salary * 0.5);
    expect(best.objective).toBeCloseTo(chosen.reduce((sum, each) => sum + each.projection, 0) + captain.projection * 0.5, 9);
    expect(new Set(chosen.map((each) => each.team)).size).toBe(2);
    expect(best.salary).toBeLessThanOrEqual(50000);
  });

  it("uses a locked player in any slot and leaves out an excluded one", () => {
    expect(lineup(withPlayer(showdown, "da", { locked: true }), "nfl-showdown").ids).toContain("da");
    expect(lineup(withPlayer(showdown, "qa", { excluded: true }), "nfl-showdown").ids).not.toContain("qa");
  });

  it("puts a forced captain in the captain slot, and follows the captain when moved", () => {
    expect(lineup(withPlayer(showdown, "ka", { captain: true }), "nfl-showdown").captain).toBe("ka");
    expect(lineup(withPlayer(showdown, "wb", { captain: true }), "nfl-showdown").captain).toBe("wb");
  });

  it("captains only a player with captain numbers", () => {
    const bare = withPlayer(showdown, "qa", { captainValue: undefined });

    expect(lineup(bare, "nfl-showdown").captain).not.toBe("qa");
    expect(() => solve(withPlayer(bare, "qa", { captain: true }), "nfl-showdown")).toThrow("no eligible roster slot");
  });

  it("says when no lineup is legal", () => {
    expect(solve(showdown.map((each) => (each.team === "BBB" ? { ...each, excluded: true } : each)), "nfl-showdown").kind).toBe("infeasible");
  });
});

/** A seeded stream of whole numbers below `limit`, so a failing pool can be run again. */
function random(seed: number) {
  let state = seed;
  return (limit: number) => {
    state = (state * 48271) % 2147483647;
    return state % limit;
  };
}

function* subsets<T>(items: T[], size: number, from = 0): Generator<T[]> {
  if (size === 0) { yield []; return; }
  for (let index = from; index <= items.length - size; index++) {
    for (const rest of subsets(items, size - 1, index + 1)) yield [items[index], ...rest];
  }
}

type Candidate = { ids: string[]; captain?: string; objective: number; salary: number };

/** The order NFL follows: score, then salary (GLOSSARY.md, "Lineup tie-break"). Lineups equal on both may differ. */
function better(a: Candidate, b: Candidate): boolean {
  if (Math.abs(a.objective - b.objective) > 1e-6) return a.objective > b.objective;
  return a.salary > b.salary;
}

/** Every legal lineup, judged by rules written apart from the solver's, and the best of them. */
function bruteForce(players: Player[], id: NflContest): { best: Candidate; legal: Map<string, Candidate> } | null {
  const usable = players.filter((each) => !each.excluded && each.projection > 0);
  const required = players.filter((each) => each.locked || each.captain).map((each) => each.id);
  const captain = players.find((each) => each.captain)?.id;
  let best: Candidate | null = null;
  const all = new Map<string, Candidate>();
  for (const chosen of subsets(usable, id === "nfl-main" ? 9 : 6)) {
    const ids = chosen.map((each) => each.id).sort();
    if (required.some((needed) => !ids.includes(needed))) continue;
    const count = (position: string) => chosen.filter((each) => each.positions[0] === position).length;
    const total = (field: "salary" | "projection") => chosen.reduce((sum, each) => sum + each[field], 0);
    const lineups: Candidate[] = [];
    if (id === "nfl-main") {
      const [rb, wr, te] = [count("RB"), count("WR"), count("TE")];
      const legal = count("QB") === 1 && count("DST") === 1 && rb >= 2 && wr >= 3 && te >= 1 && rb + wr + te === 7
        && new Set(chosen.map((each) => each.game)).size >= 2;
      if (legal) lineups.push({ ids, objective: total("projection"), salary: total("salary") });
    } else if (new Set(chosen.map((each) => each.team)).size === 2) {
      for (const lead of chosen) {
        if (!lead.captainValue || (captain && lead.id !== captain)) continue;
        lineups.push({
          ids,
          captain: lead.id,
          objective: total("projection") - lead.projection + lead.captainValue.projection,
          salary: total("salary") - lead.salary + lead.captainValue.salary,
        });
      }
    }
    for (const lineup of lineups) {
      if (lineup.salary > 50000) continue;
      all.set(key(lineup), lineup);
      if (!best || better(lineup, best)) best = lineup;
    }
  }
  return best && { best, legal: all };
}

const key = ({ ids, captain }: { ids: string[]; captain?: string }) => `${ids.join()} ${captain ?? ""}`;

/** Coarse salaries and projections, so ties happen; some pools get a lock, an exclusion or a forced captain. */
function randomPool(seed: number, id: NflContest): Player[] {
  const next = random(seed);
  const positions = id === "nfl-main"
    ? ["QB", "QB", "RB", "RB", "RB", "RB", "WR", "WR", "WR", "WR", "WR", "TE", "TE", "DST", "DST"]
    : ["QB", "QB", "RB", "RB", "WR", "WR", "TE", "K", "DST", "WR", "TE"];
  const players = positions.map((position, index) => {
    const team = id === "nfl-main" ? ["AAA", "BBB", "CCC", "DDD"][next(4)] : index % 2 ? "BBB" : "AAA";
    const game = team === "AAA" || team === "BBB" ? "AAA@BBB" : "CCC@DDD";
    const salary = id === "nfl-main" ? 3000 + next(10) * 500 : 3000 + next(16) * 500;
    const base = player(`p${String(index).padStart(2, "0")}`, position, 1 + next(40) / 2, salary, team, game);
    if (id === "nfl-main") return base;
    // ETR's captain numbers need not be exactly 1.5 times.
    return next(6) === 0 ? base : { ...base, captainValue: { salary: salary * 1.5, projection: base.projection * 1.5 + next(3) / 4 } };
  });
  const one = () => players[next(players.length)];
  if (next(3) === 0) one().locked = true;
  if (next(3) === 0) { const out = one(); if (!out.locked) out.excluded = true; }
  if (id === "nfl-showdown" && next(3) === 0) { const lead = one(); if (lead.captainValue && !lead.excluded) lead.captain = true; }
  return players;
}

describe.each<NflContest>(["nfl-main", "nfl-showdown"])("%s against brute force", (id) => {
  it("matches the best score and then salary with a legal lineup on small random pools", { timeout: 120_000 }, () => {
    let found = 0;
    for (let seed = 1; seed <= 60; seed++) {
      const players = randomPool(seed, id);
      const expected = bruteForce(players, id);
      const outcome = solve(players, id);
      if (!expected) {
        expect(outcome.kind, `seed ${seed}`).toBe("infeasible");
        continue;
      }
      found++;
      const actual = lineup(players, id);
      const same = expected.legal.get(key(actual));
      expect(same, `seed ${seed}: not a legal lineup`).toBeDefined();
      for (const seat of actual.seats) {
        const [slot, , position] = seat.split(" ");
        const fits = slot === "CPT" || (slot === "FLEX" ? id === "nfl-showdown" || ["RB", "WR", "TE"].includes(position) : slot === position);
        expect(fits, `seed ${seed}: ${seat}`).toBe(true);
      }
      expect(same!.salary, `seed ${seed}`).toBe(actual.salary);
      expect(actual.salary, `seed ${seed}`).toBe(expected.best.salary);
      expect(actual.objective, `seed ${seed}`).toBeCloseTo(expected.best.objective, 6);
    }
    expect(found).toBeGreaterThan(30);
  });
});

/** Two prices and two projections, so very many lineups tie on score and salary. */
function tiedPool(seed: number, id: NflContest): Player[] {
  const next = random(seed);
  const counts = id === "nfl-main" ? { QB: 4, RB: 8, WR: 10, TE: 5, DST: 4 } : { QB: 2, RB: 4, WR: 5, TE: 2, DST: 2 };
  return Object.entries(counts).flatMap(([position, count]) => Array.from({ length: count }, (_, number) => {
    const team = `T${next(id === "nfl-main" ? 6 : 2)}`;
    const base = player(`${position}${number}`, position, 10 + next(2) * 5, 4000 + next(2) * 1000, team, id === "nfl-main" ? `G${Number(team[1]) >> 1}` : "G0");
    return id === "nfl-main" ? base : captainable(base);
  }));
}

function shuffled<T>(items: T[], seed: number): T[] {
  const next = random(seed);
  const out = [...items];
  for (let index = out.length - 1; index > 0; index--) {
    const other = next(index + 1);
    [out[index], out[other]] = [out[other], out[index]];
  }
  return out;
}

describe.each<NflContest>(["nfl-main", "nfl-showdown"])("%s tied lineups", (id) => {
  it("gives the same lineup whatever order the rows arrive in", { timeout: 120_000 }, () => {
    for (let seed = 1; seed <= 20; seed++) {
      const players = tiedPool(seed, id);
      const expected = lineup(players, id);
      for (let order = 1; order <= 5; order++) {
        expect(lineup(shuffled(players, seed * 100 + order), id), `seed ${seed}, order ${order}`).toEqual(expected);
      }
    }
  });
});
