import { useCallback, useEffect, useRef, useState } from "react";
import type { ContestId } from "./contests";
import type { LineupPick, Player } from "./model";

type SolveMessage = { requestId: string; kind: "success"; result: { picks: LineupPick[]; objective: number; salary: number } }
  | { requestId: string; kind: "infeasible" | "error"; detail: string };
type SolveState = { status: "idle" | "solving" | "error" | "infeasible"; message?: string };

/** What a crash says, whatever threw: the raw text is for the console. */
export const STOPPED = "The optimizer stopped unexpectedly.";
const CRASHED = `${STOPPED} Try again.`;

const defaultWorker = () => new Worker(new URL("./solver.worker.ts", import.meta.url), { type: "module" });

/** Owns the browser solve lifecycle: one worker per request, stale replies dropped, cleanup on unmount. */
export function useSolver(players: Player[], { onSolved, contest, createWorker = defaultWorker }: {
  onSolved: (picks: LineupPick[]) => void; contest?: ContestId; createWorker?: () => Worker;
}) {
  const [state, setState] = useState<SolveState>({ status: "idle" });
  const workerRef = useRef<Worker | null>(null);
  const requestRef = useRef(0);

  const cancel = useCallback(() => {
    requestRef.current += 1;
    workerRef.current?.terminate();
    workerRef.current = null;
    setState({ status: "idle" });
  }, []);
  const solve = () => {
    workerRef.current?.terminate();
    const requestId = String(++requestRef.current);
    const worker = createWorker();
    workerRef.current = worker;
    setState({ status: "solving" });
    worker.onmessage = (event: MessageEvent<SolveMessage>) => {
      const message = event.data;
      if (message.requestId !== requestId || requestId !== String(requestRef.current)) return;
      worker.terminate();
      workerRef.current = null;
      if (message.kind === "success") {
        onSolved(message.result.picks);
        setState({ status: "idle" });
      } else if (message.kind === "infeasible") {
        setState({ status: "infeasible", message: message.detail });
      } else {
        console.error(message.detail);
        setState({ status: "error", message: CRASHED });
      }
    };
    worker.onerror = (event) => {
      if (requestId !== String(requestRef.current)) return;
      worker.terminate();
      workerRef.current = null;
      console.error(event.message);
      setState({ status: "error", message: CRASHED });
    };
    worker.postMessage({ players, requestId, contest });
  };
  useEffect(() => () => workerRef.current?.terminate(), []);

  return { status: state.status, message: state.message, solve, cancel };
}
