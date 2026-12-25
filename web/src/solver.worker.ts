import loadHighs from "highs";
import highsWasmUrl from "highs/runtime?url";
import { CONTESTS } from "./contests";
import { solveLineup, type SolveInput } from "./solver";

self.onmessage = async (event: MessageEvent<SolveInput>) => {
  const { players, requestId, contest: contestId = "nba" } = event.data;
  const contest = CONTESTS[contestId];
  try {
    const highs = await loadHighs({ locateFile: () => highsWasmUrl });
    const outcome = solveLineup(players, (lp) => highs.solve(lp, { output_flag: false, presolve: "on", ...contest.highs }), console.warn, contest);
    self.postMessage({ requestId, ...outcome });
  } catch (error) {
    self.postMessage({ requestId, kind: "error", detail: error instanceof Error ? error.message : String(error) });
  }
};

export {};

