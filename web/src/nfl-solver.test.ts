import { describe, expect, it } from "vitest";
import loadHighs from "highs";
import { CONTESTS, type Contest } from "./contests";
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

type Candidate = { ids: string[]; objective: number; salary: number };

/** The same order the solver follows: score, then salary, then the lowest IDs (GLOSSARY.md, "Lineup tie-break"). */
function better(a: Candidate, b: Candidate): boolean {
  if (Math.abs(a.objective - b.objective) > 1e-6) return a.objective > b.objective;
  if (a.salary !== b.salary) return a.salary > b.salary;
  const [x, y] = [a.ids.join(), b.ids.join()];
  return x < y;
}

/** Every legal lineup, judged by rules written apart from the solver's. */
function bruteForce(players: Player[], id: NflContest): Candidate | null {
  const usable = players.filter((each) => !each.excluded && each.projection > 0);
  const required = players.filter((each) => each.locked || each.captain).map((each) => each.id);
  const captain = players.find((each) => each.captain)?.id;
  let best: Candidate | null = null;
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
          objective: total("projection") - lead.projection + lead.captainValue.projection,
          salary: total("salary") - lead.salary + lead.captainValue.salary,
        });
      }
    }
    for (const lineup of lineups) if (lineup.salary <= 50000 && (!best || better(lineup, best))) best = lineup;
  }
  return best;
}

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
  it("picks the same lineup on small random pools", { timeout: 120_000 }, () => {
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
      expect(actual.ids, `seed ${seed}`).toEqual(expected.ids);
      expect(actual.salary, `seed ${seed}`).toBe(expected.salary);
      expect(actual.objective, `seed ${seed}`).toBeCloseTo(expected.objective, 6);
    }
    expect(found).toBeGreaterThan(30);
  });
});

describe("NFL Main pruning", () => {
  const whole: Contest = { ...CONTESTS["nfl-main"], prune: undefined };
  const solveWith = (players: Player[], contest: Contest) =>
    solveLineup(players, (lp) => highs.solve(lp, { output_flag: false, presolve: "on", ...contest.highs }), console.warn, contest);
  const summary = (players: Player[], contest: Contest) => {
    const outcome = solveWith(players, contest);
    if (outcome.kind !== "success") return outcome.kind;
    const { picks, objective, salary } = outcome.result;
    return { ids: picks.map(({ player }) => player.id).sort(), objective: Math.round(objective * 1e6) / 1e6, salary };
  };

  /** A pool deep enough to prune, on few games and few price and projection steps, with locks and exclusions. */
  function deepPool(seed: number): Player[] {
    const next = random(seed);
    const games = 1 + next(4);
    const spread = seed % 2 ? 40 : 8;
    // In every third pool one game is far better than the rest, so the two-game rule decides the lineup.
    const lead = seed % 3 ? 0 : 60;
    const players = (["QB", "RB", "WR", "TE", "DST"] as const).flatMap((position, index) =>
      Array.from({ length: [6, 14, 18, 8, 5][index] }, (_, number) => {
        const game = next(games);
        const base = player(`${position}${String(number).padStart(2, "0")}`, position,
          1 + next(spread) / (seed % 2 ? 2 : 1) + (game === 0 ? lead : 0), 3000 + next(lead ? 3 : 8) * 500, `T${game}${next(2)}`, `G${game}`);
        return { ...base, locked: next(40) === 0, excluded: next(10) === 0 };
      }));
    return players.map((each) => (each.excluded ? { ...each, locked: false } : each));
  }

  it("gives the same lineup, score and salary as the whole pool", { timeout: 120_000 }, () => {
    let found = 0, infeasible = 0, dropped = 0;
    for (let seed = 1; seed <= 300; seed++) {
      const players = deepPool(seed);
      dropped += players.length - CONTESTS["nfl-main"].prune!(players).length;
      const expected = summary(players, whole);
      expect(summary(players, CONTESTS["nfl-main"]), `seed ${seed}`).toEqual(expected);
      if (expected === "infeasible") infeasible++;
      else found++;
    }
    // The comparison means something only if both outcomes happen and players really are dropped.
    expect(found).toBeGreaterThan(100);
    expect(infeasible).toBeGreaterThan(20);
    expect(dropped).toBeGreaterThan(1000);
  });

  const rivals = (games: string[], fields: Partial<Player> = {}) =>
    games.flatMap((game, at) => [0, 1, 2].map((n) => ({ ...player(`r${at}${n}`, "RB", 10, 5000, `T${at}`, game), ...fields })));
  const kept = (players: Player[]) => CONTESTS["nfl-main"].prune!(players).map((each) => each.id);
  const low = player("low", "RB", 9, 5000, "T9", "G9");

  it("needs three better running backs in each of two games", () => {
    expect(kept([low, ...rivals(["G1", "G2"])])).not.toContain("low");
    expect(kept([low, ...rivals(["G1"])])).toContain("low");
    expect(kept([low, ...rivals(["G1", "G2"]).slice(1)])).toContain("low");
  });

  it("never drops a locked player, and counts only eligible players who are clearly better and no dearer", () => {
    expect(kept([{ ...low, locked: true }, ...rivals(["G1", "G2"])])).toContain("low");
    for (const fields of [{ excluded: true }, { salary: 5100 }, { projection: 9 + 1e-7 }, { game: "" }]) {
      expect(kept([low, ...rivals(["G1", "G2"], fields)]), JSON.stringify(fields)).toContain("low");
    }
  });
});
