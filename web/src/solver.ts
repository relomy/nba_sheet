import type { LineupPick, Player, Slot } from "./model";
import { eligible, SLOTS } from "./model";

export type SolveInput = { players: Player[]; requestId: string };
export type SolveResult = { picks: LineupPick[]; objective: number; salary: number; status: "optimal" };

// Lineups within this many points of the best score count as tied on score. Keep in sync with
// SCORE_TIE_TOLERANCE in src/nba_sheet/services/implementations/optimizer.py (see GLOSSARY.md, "Lineup tie-break").
// Why 1e-6: projections are quoted to a couple of decimals, so lineup totals that genuinely differ
// differ by about 0.01 or more, thousands of times the tolerance. A slate total is a few hundred
// points, where double-precision summation noise is around 1e-13 and HiGHS's feasibility tolerance
// is 1e-7, so solver noise stays below the tolerance and a real score gap stays above it.
export const SCORE_TIE_TOLERANCE = 1e-6;

// Extra LP settings for the tie-break stages; the default is the plain score-maximizing solve.
export type LpStage = {
  maximize?: "score" | "salary";
  scoreFloor?: number;
  salaryFloor?: number;
  requirePlayers?: string[];
  excludeLineup?: string[]; // player IDs of a lineup that must not be picked again in full
};

// The one eligibility rule: the solver, and the Python optimizer's `_is_candidate`, drop everyone else.
const isCandidate = (player: Player) => !player.excluded && player.projection > 0 && Number.isFinite(player.projection);

export function buildLp(players: Player[], stage: LpStage = {}): { lp: string; variables: { name: string; player: Player; slot: Slot }[] } {
  if (players.some((player) => player.locked && (player.excluded || player.projection <= 0))) {
    throw new Error("Locked players need a positive projection and cannot be excluded.");
  }
  const candidates = players.filter(isCandidate);
  const variables = candidates.flatMap((player) => SLOTS.filter((slot) => eligible(player, slot)).map((slot) => ({
    name: `x_${player.id}_${slot}`,
    player,
    slot,
  })));
  if (candidates.some((player) => player.locked && !variables.some((variable) => variable.player.id === player.id))) {
    throw new Error("A locked player has no eligible roster slot.");
  }

  const objectiveOf = (value: (player: Player) => number) =>
    variables.map(({ name, player }) => `${value(player)} ${name}`).join(" + ") || "0";
  const objective = objectiveOf(stage.maximize === "salary" ? (player) => player.salary : (player) => player.projection);
  const playerTerms = (id: string) => variables.filter((variable) => variable.player.id === id).map(({ name }) => name).join(" + ") || "0";
  const rows: string[] = [];
  for (const slot of SLOTS) {
    const terms = variables.filter((variable) => variable.slot === slot).map(({ name }) => name);
    rows.push(` slot_${slot}: ${terms.join(" + ") || "0"} = 1`);
  }
  for (const player of candidates) {
    const terms = variables.filter((variable) => variable.player.id === player.id).map(({ name }) => name);
    if (terms.length) rows.push(` player_${player.id}: ${terms.join(" + ")} ${player.locked ? "= 1" : "<= 1"}`);
  }
  rows.push(` salary_cap: ${objectiveOf((player) => player.salary)} <= 50000`);
  if (stage.scoreFloor !== undefined) rows.push(` score_floor: ${objectiveOf((player) => player.projection)} >= ${stage.scoreFloor}`);
  if (stage.salaryFloor !== undefined) rows.push(` salary_floor: ${objectiveOf((player) => player.salary)} >= ${stage.salaryFloor}`);
  for (const id of stage.requirePlayers ?? []) rows.push(` keep_${id}: ${playerTerms(id)} >= 1`);
  if (stage.excludeLineup) {
    rows.push(` other_lineup: ${stage.excludeLineup.map(playerTerms).join(" + ") || "0"} <= ${stage.excludeLineup.length - 1}`);
  }
  const binaries = variables.map(({ name }) => ` ${name}`).join("\n");
  return { lp: `Maximize\n obj: ${objective}\nSubject To\n${rows.join("\n")}\nBinary\n${binaries}\nEnd\n`, variables };
}

export function classifySolveResult(
  status: string,
  columns: Record<string, number | { Primal?: number }> | undefined,
  variables: ReturnType<typeof buildLp>["variables"],
): { kind: "success"; result: SolveResult } | { kind: "infeasible"; detail: string } {
  const normalized = status.toLowerCase();
  if (normalized.includes("infeasible") || normalized.includes("unbounded")) {
    return { kind: "infeasible", detail: "These locks and exclusions leave no legal eight-player lineup under the $50,000 cap." };
  }
  if (!normalized.includes("optimal")) throw new Error(`HiGHS returned ${status || "an unknown status"}.`);
  const solution = decodeSolution(columns ?? {}, variables);
  if (!solution) throw new Error("HiGHS reported an optimal solve, but the lineup could not be validated.");
  return { kind: "success", result: solution };
}

export function decodeSolution(
  columns: Record<string, number | { Primal?: number }>,
  variables: ReturnType<typeof buildLp>["variables"],
): SolveResult | null {
  const picks = variables.filter(({ name }) => {
    const value = columns[name];
    return (typeof value === "number" ? value : value?.Primal ?? 0) > 0.5;
  }).map(({ player, slot }) => ({ player, slot }));
  if (picks.length !== SLOTS.length) return null;
  const objective = picks.reduce((sum, { player }) => sum + player.projection, 0);
  const salary = picks.reduce((sum, { player }) => sum + player.salary, 0);
  if (salary > 50000 || new Set(picks.map(({ player }) => player.id)).size !== SLOTS.length) return null;
  return { picks, objective, salary, status: "optimal" };
}


export type HighsSolve = (lp: string) => { Status: string; Columns?: object };

/**
 * Solve for the best score, then the highest total salary among lineups tied on score,
 * then the lineup holding the lowest player IDs among those tied on both (GLOSSARY.md,
 * "Lineup tie-break"). Each stage pins the earlier stages, so the score objective is never perturbed.
 * Player IDs compare by UTF-16 code unit, which matches Python's code-point order for ASCII/BMP IDs.
 * A failed salary stage is reported through `warn` and keeps the best-score lineup.
 */
export function solveLineup(
  players: Player[],
  solve: HighsSolve,
  warn: (message: string) => void = console.warn,
): ReturnType<typeof classifySolveResult> {
  const run = (stage: LpStage) => {
    const { lp, variables } = buildLp(players, stage);
    const output = solve(lp);
    return classifySolveResult(output.Status, output.Columns as Record<string, { Primal?: number }> | undefined, variables);
  };
  const first = run({});
  if (first.kind !== "success") return first;

  const scoreFloor = first.result.objective - SCORE_TIE_TOLERANCE;
  // The best-score lineup satisfies the pinned score, so this stage is feasible; any other outcome is a failure.
  const bySalary = run({ maximize: "salary", scoreFloor });
  if (bySalary.kind !== "success") warn(`Lineup tie-break salary stage found no lineup (${bySalary.detail}); keeping the best-score lineup.`);
  let best = bySalary.kind === "success" ? bySalary.result : first.result;
  const tied: LpStage = { scoreFloor, salaryFloor: best.salary };

  let ids = new Set(best.picks.map(({ player }) => player.id));
  // Infeasible here means no other lineup ties; HiGHS failures other than infeasible throw from classifySolveResult.
  if (run({ ...tied, excludeLineup: [...ids] }).kind !== "success") return { kind: "success", result: best };

  const candidateIds = [...new Set(players.filter(isCandidate).map((player) => player.id))].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  const kept: string[] = [];
  for (const id of candidateIds) {
    if (kept.length === ids.size) break;
    if (ids.has(id)) {
      kept.push(id);
      continue;
    }
    const alternative = run({ ...tied, requirePlayers: [...kept, id] });
    if (alternative.kind === "success") {
      best = alternative.result;
      ids = new Set(best.picks.map(({ player }) => player.id));
      kept.push(id);
    }
  }
  return { kind: "success", result: best };
}
