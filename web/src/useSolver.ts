import { useCallback, useEffect, useRef, useState } from "react";
import type { LineupPick, Player } from "./model";
import { poolFingerprint } from "./model";

type SolveMessage = { requestId: string; kind: "success"; result: { picks: LineupPick[]; objective: number; salary: number } }
  | { requestId: string; kind: "infeasible" | "error"; detail: string };
type SolveState = { status: "idle" | "solving" | "error" | "infeasible"; message?: string };

const defaultWorker = () => new Worker(new URL("./solver.worker.ts", import.meta.url), { type: "module" });

/** Owns the browser solve lifecycle: one worker per request, stale replies dropped, cleanup on unmount. */
export function useSolver(players: Player[], { onSolved, createWorker = defaultWorker }: { onSolved: (picks: LineupPick[]) => void; createWorker?: () => Worker }) {
  const [lineup, setLineup] = useState<LineupPick[]>([]);
  const [solvedFingerprint, setSolvedFingerprint] = useState("");
  const [state, setState] = useState<SolveState>({ status: "idle" });
  const workerRef = useRef<Worker | null>(null);
  const requestRef = useRef(0);
  const currentFingerprint = poolFingerprint(players);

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
        setLineup(message.result.picks);
        onSolved(message.result.picks);
        setSolvedFingerprint(currentFingerprint);
        setState({ status: "idle" });
      } else {
        setState({ status: message.kind, message: message.detail });
      }
    };
    worker.onerror = (event) => {
      if (requestId !== String(requestRef.current)) return;
      worker.terminate();
      workerRef.current = null;
      setState({ status: "error", message: event.message || "The solver worker stopped unexpectedly." });
    };
    worker.postMessage({ players, requestId });
  };
  const toggleSolve = () => {
    if (workerRef.current) cancel();
    else solve();
  };
  const reset = () => {
    cancel();
    setLineup([]);
    onSolved([]);
  };
  useEffect(() => () => workerRef.current?.terminate(), []);

  return { status: state.status, message: state.message, lineup, isStale: Boolean(lineup.length && solvedFingerprint !== currentFingerprint), solve, cancel, toggleSolve, reset };
}
