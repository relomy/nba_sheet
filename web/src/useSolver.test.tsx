import { act, cleanup, renderHook } from "@testing-library/react";
import { FakeWorker } from "./fake-worker";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LineupPick, Player } from "./model";
import { useSolver } from "./useSolver";

afterEach(cleanup);

const player = (id: string, projection = 30): Player =>
  ({ id, name: `Player ${id}`, team: "BOS", positions: ["PG"], salary: 5000, projection, minutes: 30, locked: false, excluded: false });
const pick: LineupPick = { player: player("1"), slot: "PG" };
const success = (requestId: string) => ({ requestId, kind: "success", result: { picks: [pick], objective: 1, salary: 5000 } });

function setup(initial: Player[] = [player("1")]) {
  const workers: FakeWorker[] = [];
  const onSolved = vi.fn();
  const createWorker = () => {
    const worker = new FakeWorker();
    workers.push(worker);
    return worker as unknown as Worker;
  };
  const hook = renderHook(({ players }) => useSolver(players, { onSolved, createWorker }), { initialProps: { players: initial } });
  return { workers, onSolved, ...hook };
}

describe("useSolver", () => {
  it("posts the pool to a fresh worker and reports the solved lineup", () => {
    const { result, workers, onSolved } = setup();
    act(() => result.current.solve());

    expect(result.current.status).toBe("solving");
    expect(workers[0].posted).toEqual([{ players: [player("1")], requestId: "1" }]);
    workers[0].reply(success("1"));

    expect(result.current.status).toBe("idle");
    expect(onSolved).toHaveBeenCalledWith([pick]);
    expect(workers[0].terminated).toBe(true);
  });

  it("ignores a reply from a superseded request", () => {
    const { result, workers, onSolved } = setup();
    act(() => result.current.solve());
    act(() => result.current.solve());
    expect(workers[0].terminated).toBe(true);

    workers[0].reply(success("1"));
    expect(result.current.status).toBe("solving");
    expect(onSolved).not.toHaveBeenCalled();

    workers[1].reply(success("2"));
    expect(onSolved).toHaveBeenCalledOnce();
  });

  it("cancels a solve mid-flight and discards its late reply", () => {
    const { result, workers, onSolved } = setup();
    act(() => result.current.solve());
    act(() => result.current.cancel());

    expect(result.current.status).toBe("idle");
    expect(workers[0].terminated).toBe(true);
    workers[0].reply(success("1"));
    expect(onSolved).not.toHaveBeenCalled();
  });

  it("surfaces infeasible results with the worker's detail", () => {
    const { result, workers } = setup();
    act(() => result.current.solve());
    workers[0].reply({ requestId: "1", kind: "infeasible", detail: "No lineup fits." });

    expect(result.current.status).toBe("infeasible");
    expect(result.current.message).toBe("No lineup fits.");
  });

  it("reports a worker error in plain words and terminates the worker", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const { result, workers } = setup();
    act(() => result.current.solve());
    workers[0].fail("boom");

    expect(result.current.status).toBe("error");
    expect(result.current.message).toBe("The optimizer stopped unexpectedly. Try again.");
    expect(console.error).toHaveBeenCalledWith("boom");
    expect(workers[0].terminated).toBe(true);
  });

  it("says the same when the solve throws inside the worker", () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const { result, workers } = setup();
    act(() => result.current.solve());
    workers[0].reply({ requestId: "1", kind: "error", detail: "TypeError: x is undefined" });

    expect(result.current.status).toBe("error");
    expect(logged).toHaveBeenCalledWith("TypeError: x is undefined");

    expect(result.current.message).toBe("The optimizer stopped unexpectedly. Try again.");
  });

  it("terminates an in-flight worker on unmount", () => {
    const { result, workers, unmount } = setup();
    act(() => result.current.solve());
    unmount();

    expect(workers[0].terminated).toBe(true);
  });
});
