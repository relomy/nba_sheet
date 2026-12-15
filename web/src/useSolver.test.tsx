import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LineupPick, Player } from "./model";
import { useSolver } from "./useSolver";

afterEach(cleanup);

class FakeWorker {
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: ErrorEvent) => void) | null = null;
  terminated = false;
  posted: unknown[] = [];
  postMessage(message: unknown) { this.posted.push(message); }
  terminate() { this.terminated = true; }
  reply(data: unknown) { act(() => this.onmessage?.(new MessageEvent("message", { data }))); }
  fail(message: string) { act(() => this.onerror?.({ message } as ErrorEvent)); }
}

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
    expect(result.current.lineup).toEqual([pick]);
    expect(result.current.isStale).toBe(false);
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
    expect(result.current.lineup).toEqual([pick]);
    expect(onSolved).toHaveBeenCalledOnce();
  });

  it("cancels a solve mid-flight and discards its late reply", () => {
    const { result, workers, onSolved } = setup();
    act(() => result.current.solve());
    act(() => result.current.cancel());

    expect(result.current.status).toBe("idle");
    expect(workers[0].terminated).toBe(true);
    workers[0].reply(success("1"));
    expect(result.current.lineup).toEqual([]);
    expect(onSolved).not.toHaveBeenCalled();
  });

  it("starts and cancels the same worker when toggled twice before a render", () => {
    const { result, workers } = setup();
    act(() => {
      result.current.toggleSolve();
      result.current.toggleSolve();
    });

    expect(workers).toHaveLength(1);
    expect(workers[0].terminated).toBe(true);
    expect(result.current.status).toBe("idle");
  });

  it("surfaces infeasible results with the worker's detail", () => {
    const { result, workers } = setup();
    act(() => result.current.solve());
    workers[0].reply({ requestId: "1", kind: "infeasible", detail: "No lineup fits." });

    expect(result.current.status).toBe("infeasible");
    expect(result.current.message).toBe("No lineup fits.");
  });

  it("reports a worker error and terminates the worker", () => {
    const { result, workers } = setup();
    act(() => result.current.solve());
    workers[0].fail("boom");

    expect(result.current.status).toBe("error");
    expect(result.current.message).toBe("boom");
    expect(workers[0].terminated).toBe(true);
  });

  it("falls back to a default message when the worker error has none", () => {
    const { result, workers } = setup();
    act(() => result.current.solve());
    workers[0].fail("");

    expect(result.current.message).toBe("The solver worker stopped unexpectedly.");
  });

  it("marks the lineup stale after a pool edit and fresh after re-solving", () => {
    const { result, workers, rerender } = setup();
    act(() => result.current.solve());
    workers[0].reply(success("1"));
    expect(result.current.isStale).toBe(false);

    rerender({ players: [player("1", 99)] });
    expect(result.current.isStale).toBe(true);

    act(() => result.current.solve());
    workers[1].reply(success("2"));
    expect(result.current.isStale).toBe(false);
  });

  it("is never stale before a lineup exists", () => {
    const { result, rerender } = setup();
    rerender({ players: [player("1", 99)] });
    expect(result.current.isStale).toBe(false);
  });

  it("reset cancels, clears the lineup and reports an empty lineup", () => {
    const { result, workers, onSolved } = setup();
    act(() => result.current.solve());
    workers[0].reply(success("1"));
    act(() => result.current.solve());
    act(() => result.current.reset());

    expect(workers[1].terminated).toBe(true);
    expect(result.current.status).toBe("idle");
    expect(result.current.lineup).toEqual([]);
    expect(onSolved).toHaveBeenLastCalledWith([]);
  });

  it("terminates an in-flight worker on unmount", () => {
    const { result, workers, unmount } = setup();
    act(() => result.current.solve());
    unmount();

    expect(workers[0].terminated).toBe(true);
  });
});
