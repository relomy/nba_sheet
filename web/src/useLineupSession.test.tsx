import { act, cleanup, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { FakeWorker } from "./fake-worker";
import type { LineupPick } from "./model";
import { stateKey } from "./personal-state";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";
import { useLineupSession, type LineupSession } from "./useLineupSession";

beforeEach(() => localStorage.clear());
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const slate = () => parseSnapshot(example);
/** Another slate with the same player IDs, every projection ten points higher. */
const otherSlate = (): SlateSnapshot => {
  const base = slate();
  return { ...base, snapshotId: "saved-other", players: base.players.map((player) => ({ ...player, projection: player.projection + 10 })) };
};

const idOf = (name: string) => slate().players.find((player) => player.name === name)!.id;
const REAVES = idOf("Austin Reaves");
const WHITE = idOf("Derrick White");

/** The published lineup with Derrick White in Austin Reaves's place, listed back to front. */
const solvedPicks = (): LineupPick[] => {
  const { players, recommendation } = slate();
  return recommendation.picks.map(({ slot, player }) => ({ slot, player: player.id === REAVES ? players.find(({ id }) => id === WHITE)! : player })).reverse();
};
const namesOf = (picks: LineupPick[]) => picks.map(({ player }) => player.name);
const find = (session: LineupSession, id: string) => session.players.find((player) => player.id === id)!;
const saved = (snapshot: SlateSnapshot, id: string) =>
  (JSON.parse(localStorage.getItem(stateKey(snapshot))!) as { players: { id: string; projection: number; locked: boolean; excluded: boolean }[] }).players.find((player) => player.id === id);

/** Renders the session as the app does, in StrictMode, keeping what every render saw. */
function setup(initial: SlateSnapshot | null = slate()) {
  const workers: FakeWorker[] = [];
  const onSolved = vi.fn();
  const createWorker = () => {
    const worker = new FakeWorker();
    workers.push(worker);
    return worker as unknown as Worker;
  };
  const renders: { snapshot: SlateSnapshot | null; session: LineupSession }[] = [];
  const hook = renderHook(({ snapshot }) => {
    const session = useLineupSession(snapshot, { onSolved, createWorker });
    renders.push({ snapshot, session });
    return session;
  }, { initialProps: { snapshot: initial }, wrapper: StrictMode });
  const session = () => hook.result.current;
  const run = (step: (current: LineupSession) => void) => act(() => step(session()));
  const optimize = () => { run((current) => current.optimize()); return workers.at(-1)!; };
  const succeed = (worker: FakeWorker, picks = solvedPicks()) => {
    const { requestId } = worker.posted[0] as { requestId: string };
    worker.reply({ requestId, kind: "success", result: { picks, objective: 1, salary: 50000 } });
  };
  const refuse = (worker: FakeWorker) => {
    const { requestId } = worker.posted[0] as { requestId: string };
    worker.reply({ requestId, kind: "infeasible", detail: "No lineup fits." });
  };
  return { session, run, optimize, succeed, refuse, workers, onSolved, renders, show: (snapshot: SlateSnapshot | null) => hook.rerender({ snapshot }) };
}

const EDITS: [string, (session: LineupSession) => void][] = [
  ["a new projection", (session) => session.actions.project(REAVES, 40)],
  ["a lock", (session) => session.actions.lock(REAVES)],
  ["an exclusion", (session) => session.actions.exclude(REAVES)],
  ["an undo", (session) => session.actions.undo(REAVES)],
  ["a reset", (session) => session.reset()],
];

describe("editing", () => {
  it.each(EDITS)("cancels a running solve on %s", (_, edit) => {
    const { session, run, optimize, succeed, onSolved } = setup();
    const worker = optimize();
    expect(session().solving).toBe(true);

    run(edit);

    expect(session().solving).toBe(false);
    expect(worker.terminated).toBe(true);
    succeed(worker);
    expect(session().mine).toBeNull();
    expect(onSolved).not.toHaveBeenCalled();
  });

  it.each(EDITS)("clears a solve failure on %s", (_, edit) => {
    const { session, run, optimize, refuse } = setup();
    refuse(optimize());
    expect(session().failure).toBe("No lineup fits.");

    run(edit);

    expect(session().failure).toBe("");
  });

  it("keeps a player either locked or excluded, and undoes all three choices", () => {
    const { session, run } = setup();
    run((current) => current.actions.project(REAVES, 40));
    run((current) => current.actions.lock(REAVES));
    run((current) => current.actions.exclude(REAVES));
    expect(find(session(), REAVES)).toMatchObject({ projection: 40, locked: false, excluded: true });
    run((current) => current.actions.lock(REAVES));
    expect(find(session(), REAVES)).toMatchObject({ locked: true, excluded: false });

    run((current) => current.actions.undo(REAVES));

    expect(find(session(), REAVES)).toMatchObject({ projection: 36.2, locked: false, excluded: false });
    expect(session().hasChanges).toBe(false);
  });

  it("keeps the edits when the browser will not save them", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    const { session, run } = setup();

    run((current) => current.actions.exclude(REAVES));

    expect(find(session(), REAVES).excluded).toBe(true);
  });
});

describe("the solved lineup", () => {
  it("opens on the published lineup, with nothing to report", () => {
    const { session } = setup();

    expect(namesOf(session().builtIn)).toEqual(namesOf(slate().recommendation.picks));
    expect(session()).toMatchObject({ mine: null, comparison: "", changeBar: null, hasChanges: false, solving: false, failure: "" });
  });

  it("posts the edited pool, then seats Mine like Built-in and scores both with the current projections", () => {
    const { session, run, optimize, succeed, onSolved } = setup();
    run((current) => current.actions.project(WHITE, 41.2));
    const worker = optimize();
    expect((worker.posted[0] as { players: unknown }).players).toEqual(session().players);

    succeed(worker);

    expect(onSolved).toHaveBeenCalledOnce();
    expect(session().solving).toBe(false);
    expect(namesOf(session().mine!)).toEqual(namesOf(session().builtIn).map((name) => (name === "Austin Reaves" ? "Derrick White" : name)));
    expect(session().comparison).toBe("Mine is 5.0 points higher, using your projections.");
    run((current) => current.actions.project(WHITE, 31.2));
    expect(session().mine![0].player.projection).toBe(31.2);
    expect(session().comparison).toBe("Mine is 5.0 points lower, using your projections.");
  });

  it("counts changes against the ones Mine was solved with", () => {
    const { session, run, optimize, succeed } = setup();
    run((current) => current.actions.exclude(REAVES));
    expect(session().changeBar).toEqual({ text: "1 change", canOptimize: true });
    succeed(optimize());
    expect(session().changeBar).toBeNull();

    run((current) => current.actions.lock(WHITE));
    run((current) => current.actions.project(WHITE, 40));
    expect(session().changeBar).toEqual({ text: "2 new changes", canOptimize: true });

    run((current) => current.actions.undo(WHITE));
    expect(session().changeBar).toBeNull();
    run((current) => current.actions.undo(REAVES));
    expect(session().changeBar).toEqual({ text: "All changes undone", canOptimize: false });
    expect(session().hasChanges).toBe(false);
  });

  it("counts a new value for an already edited projection", () => {
    const { session, run, optimize, succeed } = setup();
    run((current) => current.actions.project(WHITE, 40));
    succeed(optimize());

    run((current) => current.actions.project(WHITE, 41));

    expect(session().changeBar).toEqual({ text: "1 new change", canOptimize: true });
  });

  it("is discarded by a reset, along with every edit, lock and exclusion", () => {
    const { session, run, optimize, succeed } = setup();
    run((current) => current.actions.project(WHITE, 40));
    run((current) => current.actions.lock(WHITE));
    run((current) => current.actions.exclude(REAVES));
    succeed(optimize());

    run((current) => current.reset());

    expect(session().players).toEqual(slate().players);
    expect(session()).toMatchObject({ mine: null, comparison: "", changeBar: null, hasChanges: false });
    expect(saved(slate(), WHITE)).toEqual({ id: WHITE, projection: slate().players.find(({ id }) => id === WHITE)!.projection, locked: false, excluded: false });
  });

  it("is not built by a solve that was cancelled", () => {
    const { session, run, optimize, succeed } = setup();
    const worker = optimize();

    run((current) => current.cancel());
    succeed(worker);

    expect(session()).toMatchObject({ solving: false, mine: null });
  });
});

describe("a new snapshot", () => {
  it("never renders or saves the last one's players as its own", () => {
    const first = slate();
    const second = otherSlate();
    const writes = vi.spyOn(Storage.prototype, "setItem");
    const { session, run, show, renders } = setup(first);
    run((current) => current.actions.project(REAVES, 40));

    show(second);

    for (const { snapshot, session: { players, source } } of renders) {
      expect(source.get(REAVES)!.projection).toBe(snapshot!.players.find(({ id }) => id === REAVES)!.projection);
      expect(players.find(({ id }) => id === REAVES)!.projection).not.toBe(snapshot === second ? 40 : 46.2);
    }
    const written = writes.mock.calls.filter(([key]) => key === stateKey(second)).map(([, value]) => (JSON.parse(value) as { players: { id: string; projection: number }[] }).players.find(({ id }) => id === REAVES)!.projection);
    expect(new Set(written)).toEqual(new Set([46.2]));
    expect(session().hasChanges).toBe(false);
    expect(saved(first, REAVES)!.projection).toBe(40);
    expect(saved(second, REAVES)!.projection).toBe(46.2);

    run((current) => current.actions.exclude(REAVES));
    expect(saved(second, REAVES)).toMatchObject({ projection: 46.2, excluded: true });
    expect(saved(first, REAVES)).toMatchObject({ projection: 40, excluded: false });

    show(slate());
    expect(find(session(), REAVES)).toMatchObject({ projection: 40, excluded: false });
  });

  it("discards Mine and cancels a running solve, even if it reuses the version", () => {
    const { session, optimize, succeed, show, onSolved } = setup();
    succeed(optimize());
    const worker = optimize();
    onSolved.mockClear();

    show(slate());

    expect(session()).toMatchObject({ solving: false, mine: null, changeBar: null });
    expect(worker.terminated).toBe(true);
    succeed(worker);
    expect(session().mine).toBeNull();
    expect(onSolved).not.toHaveBeenCalled();
  });

  it("clears the last one's solve failure", () => {
    const { session, optimize, refuse, show } = setup();
    refuse(optimize());

    show(otherSlate());

    expect(session().failure).toBe("");
  });

  it("restores saved edits when the same slate is imported again", () => {
    const { session, run, show } = setup();
    run((current) => current.actions.lock(WHITE));

    show(null);
    expect(session()).toMatchObject({ players: [], builtIn: [], hasChanges: false });
    show(slate());

    expect(find(session(), WHITE).locked).toBe(true);
    expect(session().changeBar).toEqual({ text: "1 change", canOptimize: true });
  });
});
