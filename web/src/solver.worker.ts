import loadHighs from "highs";
import highsWasmUrl from "highs/runtime?url";
import { solveLineup, type SolveInput } from "./solver";

self.onmessage = async (event: MessageEvent<SolveInput>) => {
  const { players, requestId } = event.data;
  try {
    const highs = await loadHighs({ locateFile: () => highsWasmUrl });
    const outcome = solveLineup(players, (lp) => highs.solve(lp, { output_flag: false, presolve: "on" }));
    self.postMessage({ requestId, ...outcome });
  } catch (error) {
    self.postMessage({ requestId, kind: "error", detail: error instanceof Error ? error.message : String(error) });
  }
};

export {};

