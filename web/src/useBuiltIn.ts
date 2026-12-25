import { useEffect, useState } from "react";
import type { LineupPick } from "./model";
import { arrangeNfl, type NflSlate } from "./nfl-lineup";
import { useSolver } from "./useSolver";

const NONE: LineupPick[] = [];

/** The best lineup from ETR's untouched projections, solved in the browser. */
export function useBuiltIn(slate: NflSlate): { picks: LineupPick[]; building: boolean; failure: string; retry: (() => void) | null } {
  const [solved, setSolved] = useState<{ slate: NflSlate; picks: LineupPick[] }>({ slate, picks: [] });
  const picks = solved.slate === slate ? solved.picks : NONE;
  const solver = useSolver(slate.players, {
    contest: slate.contest,
    onSolved: (found) => setSolved({ slate, picks: arrangeNfl(slate.contest, found, []) }),
  });
  useEffect(() => {
    if (slate.problem) solver.cancel();
    else solver.solve();
  }, [slate]);
  const failure = slate.problem
    ?? (solver.status === "infeasible" ? "No legal lineup can be built from these projections."
      : solver.status === "error" ? `The lineup couldn't be built. ${solver.message}` : "");
  return { picks, building: !failure && !picks.length, failure, retry: solver.status === "error" ? solver.solve : null };
}
