import { act, cleanup, renderHook } from "@testing-library/react";
import { StrictMode, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { FakeWorker } from "./fake-worker";
import type { LineupPick } from "./model";
import { parseNflFile } from "./nfl";
import { arrangeNfl, nflPool, nflSlate, showdownKey, type NflSlate } from "./nfl-lineup";
import { useLineup, type LineupSession } from "./useLineupSession";

beforeEach(() => localStorage.clear());
afterEach(cleanup);

const file = (players: object[] = showdown.players) => parseNflFile({ ...showdown, players }, "showdown");
const game = (players: object[] = showdown.players) => nflSlate(file(players), showdownKey("KC@DEN"));
const [QB, ZED, LONG] = ["Sample Quarterback", "Zed Receiver", "Bartholomew Montgomery-Featherstonehaugh III"];
const idOf = (slate: NflSlate, name: string) => slate.players.find((player) => player.name === name)!.id;

function setup(slate = game()) {
  const workers: FakeWorker[] = [];
  const createWorker = () => {
    const worker = new FakeWorker();
    workers.push(worker);
    return worker as unknown as Worker;
  };
  const hook = renderHook(() => {
    const [pool] = useState(() => nflPool(slate));
    return useLineup(pool, [], { onSolved: vi.fn(), createWorker });
  }, { wrapper: StrictMode });
  const session = () => hook.result.current;
  const run = (step: (current: LineupSession) => void) => act(() => step(session()));
  const player = (name: string) => session().players.find((each) => each.name === name)!;
  return { slate, session, run, player, workers, unmount: hook.unmount };
}

describe("NFL slates", () => {
  describe("a Showdown slate's label", () => {
    const row = (team: string) => ({ ...showdown.players[0], slate: "Other", team });
    const label = (...teams: string[]) => nflSlate(file(teams.map(row)), showdownKey("Other")).label;

    it("names the two teams in alphabetical order, whatever ETR calls the slate", () => {
      expect(label("SEA", "LAR", "SEA")).toBe("LAR / SEA");
      expect(game().label).toBe("DEN / KC");
    });

    it("keeps ETR's name for one team or more than two", () => {
      expect(label("SEA", "SEA")).toBe("Other");
      expect(label("SEA", "LAR", "HOU")).toBe("Other");
    });

    it("counts a team once whatever space surrounds it", () => {
      expect(label("SEA", "SEA ", "LAR")).toBe("LAR / SEA");
    });

    it("leaves ETR's slate value as the key", () => {
      expect(game().key).toBe("showdown:KC@DEN");
    });
  });

  it("gives each row a stable ID that the solver can name", () => {
    const ids = game().players.map((player) => player.id);

    expect(ids).toEqual(game([...showdown.players].reverse()).players.map((player) => player.id).reverse());
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ids) expect(id).toMatch(/^[A-Za-z0-9_]+$/);
  });

  it("refuses a lineup, but keeps every row, when two rows share a name, position and team", () => {
    const slate = game([...showdown.players, showdown.players[1]]);

    expect(slate.problem).toBe("Zed Receiver is listed twice with the same position and team, so no lineup can be built.");
    expect(slate.players).toHaveLength(4);
    expect(new Set(slate.players.map((player) => player.id)).size).toBe(4);
  });

  it("refuses a lineup for a game without captain numbers", () => {
    expect(game(showdown.players.map((player) => ({ ...player, cpt_salary: null }))).problem).toContain("no captain numbers");
  });

  it("keeps a version until the slate's rows change", () => {
    const other = showdown.players.map((player) => (player.slate === "BUF@MIA" ? { ...player, ceiling: 99 } : player));

    expect(game(other).version).toBe(game().version);
    expect(game(showdown.players.map((player) => ({ ...player, ceiling: 99 }))).version).not.toBe(game().version);
  });

  it("orders a Main lineup by slot, keeping the earlier FLEX", () => {
    const pick = (id: string, position: string, projection: number) =>
      ({ slot: "FLEX" as const, player: { id, name: id, team: "A", positions: [position], salary: 1000 * projection, projection, minutes: 0, locked: false, excluded: false } });
    const picks: LineupPick[] = [pick("d", "DST", 5), pick("w1", "WR", 9), pick("w2", "WR", 8), pick("w3", "WR", 7), pick("w4", "WR", 6),
      pick("t", "TE", 6), pick("r1", "RB", 9), pick("r2", "RB", 8), pick("q", "QB", 20)];
    const order = (preferred: LineupPick[]) => arrangeNfl("nfl-main", picks, preferred).map(({ slot, player }) => `${slot} ${player.id}`);

    expect(order([])).toEqual(["QB q", "RB r1", "RB r2", "WR w1", "WR w2", "WR w3", "TE t", "FLEX w4", "DST d"]);
    expect(order([pick("w2", "WR", 8)])).toEqual(["QB q", "RB r1", "RB r2", "WR w1", "WR w3", "WR w4", "TE t", "FLEX w2", "DST d"]);
  });
});

describe("an NFL lineup session", () => {
  it("sets the captain projection to 1.5 times an edit, and gives ETR's own back when it is undone", () => {
    const { slate, run, player } = setup();
    // ETR's 25.9 is not 1.5 times 17.25.
    expect(player(LONG).captainValue!.projection).toBe(25.9);

    run((session) => session.actions.project(idOf(slate, LONG), 22.3));
    expect(player(LONG).captainValue).toEqual({ salary: 12300, projection: 33.5 });
    // To one decimal, halves up, whatever floating point makes of the product.
    for (const [edit, captain] of [[31.5, 47.3], [0.1, 0.2], [2.7, 4.1], [17.25, 25.9], [20, 30], [0, 0]]) {
      run((session) => session.actions.project(idOf(slate, LONG), edit));
      expect([edit, player(LONG).captainValue!.projection]).toEqual([edit, captain]);
    }
    run((session) => session.actions.undo(idOf(slate, LONG)));
    expect(player(LONG).captainValue!.projection).toBe(25.9);
  });

  it("keeps one captain, which implies a lock and counts as one change", () => {
    const { slate, session, run, player } = setup();

    run((current) => current.actions.captain(idOf(slate, QB)));
    expect(player(QB).captain).toBe(true);
    expect(session().changeBar?.text).toBe("1 change");
    run((current) => current.actions.captain(idOf(slate, ZED)));
    expect([player(QB).captain, player(ZED).captain]).toEqual([false, true]);
    expect(session().changeBar?.text).toBe("1 change");
    run((current) => current.actions.captain(idOf(slate, ZED)));
    expect([player(ZED).captain, player(ZED).locked]).toEqual([false, false]);
    expect(session().changeBar).toBeNull();
  });

  it("clears the captaincy and lock on Lock or Exclude, and an exclusion on Captain", () => {
    const { slate, run, player } = setup();
    const id = idOf(slate, QB);
    const state = () => [player(QB).captain ?? false, player(QB).locked, player(QB).excluded];

    run((current) => current.actions.captain(id));
    run((current) => current.actions.exclude(id));
    expect(state()).toEqual([false, false, true]);
    run((current) => current.actions.captain(id));
    expect(state()).toEqual([true, false, false]);
    run((current) => current.actions.lock(id));
    expect(state()).toEqual([false, false, false]);
  });

  it("solves as a Showdown and seats the captain with captain salary and points", () => {
    const { slate, session, run, workers } = setup();
    run((current) => current.optimize());
    const posted = workers.at(-1)!.posted[0] as { requestId: string; contest: string };
    expect(posted.contest).toBe("nfl-showdown");

    const [captain, flex] = slate.players;
    workers.at(-1)!.reply({ requestId: posted.requestId, kind: "success", result: { picks: [{ slot: "FLEX", player: flex }, { slot: "CPT", player: captain }], objective: 1, salary: 1 } });

    expect(session().mine!.map(({ slot, player }) => [slot, player.salary, player.projection]))
      .toEqual([["CPT", 15000, 33.75], ["FLEX", 5000, 10]]);
  });

  it("saves edits for its own slate and restores them", () => {
    const first = setup();
    first.run((current) => current.actions.captain(idOf(first.slate, QB)));
    first.run((current) => current.actions.project(idOf(first.slate, ZED), 30));
    first.unmount();

    const again = setup();
    expect(again.player(QB).captain).toBe(true);
    expect([again.player(ZED).projection, again.player(ZED).captainValue!.projection]).toEqual([30, 45]);
    expect(setup(nflSlate(file(), showdownKey("BUF@MIA"))).session().hasChanges).toBe(false);
    expect(setup(game(showdown.players.map((player) => ({ ...player, ceiling: 1 })))).session().hasChanges).toBe(false);
  });

  it("keeps a lock or exclusion on a player with no projection", () => {
    const slate = () => nflSlate(file(), showdownKey("BUF@MIA"));
    const first = setup(slate());
    first.run((current) => current.actions.exclude(idOf(first.slate, "Other Slate Kicker")));
    expect(first.session().changeBar?.text).toBe("1 change");
    first.unmount();

    expect(setup(slate()).player("Other Slate Kicker").excluded).toBe(true);
  });
});
