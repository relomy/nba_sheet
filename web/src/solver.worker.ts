import loadHighs from "highs";
import highsWasmUrl from "highs/runtime?url";
import { buildLp, classifySolveResult, type SolveInput } from "./solver";

self.onmessage = async (event: MessageEvent<SolveInput>) => {
  const { players, requestId } = event.data;
  try {
    const highs = await loadHighs({ locateFile: () => highsWasmUrl });
    const { lp, variables } = buildLp(players);
    const result = highs.solve(lp, { output_flag: false, presolve: "on" });
    const outcome = classifySolveResult(result.Status, result.Columns as Record<string, { Primal?: number }> | undefined, variables);
    self.postMessage({ requestId, ...outcome });
  } catch (error) {
    self.postMessage({ requestId, kind: "error", detail: error instanceof Error ? error.message : String(error) });
  }
};

export {};

