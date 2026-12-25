import { CONTESTS, rosterSize, slotValue, type Contest, type ContestId, type ContestSlot } from "./contests";
import type { LineupPick, Player } from "./model";

export type SolveInput = { players: Player[]; requestId: string; contest?: ContestId };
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

type Value = { salary: number; projection: number };

// The one eligibility rule: the solver, and the Python optimizer's `_is_candidate`, drop everyone else.
const fills = (player: Player, slot: ContestSlot) => {
  const value = slotValue(player, slot);
  return !player.excluded && value !== undefined && value.projection > 0 && Number.isFinite(value.projection)
    && Number.isFinite(value.salary) && slot.accepts(player);
};

type Variable = { name: string; player: Player; slot: ContestSlot["id"]; value: Value };

export function buildLp(players: Player[], stage: LpStage = {}, contest: Contest = CONTESTS.nba): { lp: string; variables: Variable[] } {
  const required = (player: Player) => Boolean(player.locked || player.captain);
  if (players.some((player) => required(player) && (player.excluded || player.projection <= 0))) {
    throw new Error("Locked players need a positive projection and cannot be excluded.");
  }
  const variables: Variable[] = players.flatMap((player) => contest.slots.filter((slot) => fills(player, slot)).map((slot) => ({
    name: `x_${player.id}_${slot.id}`,
    player,
    slot: slot.id,
    value: slotValue(player, slot)!,
  })));
  const captainSlots = new Set(contest.slots.filter((slot) => slot.captain).map((slot) => slot.id));
  const byPlayer = new Map<string, Variable[]>();
  for (const variable of variables) byPlayer.set(variable.player.id, [...(byPlayer.get(variable.player.id) ?? []), variable]);
  if (players.some((player) => required(player) && !byPlayer.has(player.id))
    || players.some((player) => player.captain && !byPlayer.get(player.id)!.some(({ slot }) => captainSlots.has(slot)))) {
    throw new Error("A locked player has no eligible roster slot.");
  }

  const sum = (list: Variable[]) => list.map(({ name }) => name).join(" + ") || "0";
  const weighted = (field: keyof Value) => variables.map(({ name, value }) => `${value[field]} ${name}`).join(" + ") || "0";
  const playerTerms = (id: string) => sum(byPlayer.get(id) ?? []);
  const rows: string[] = [];
  for (const slot of contest.slots) {
    rows.push(` slot_${slot.id}: ${sum(variables.filter((variable) => variable.slot === slot.id))} = ${slot.count}`);
  }
  for (const [id, own] of byPlayer) {
    rows.push(` player_${id}: ${sum(own)} ${required(own[0].player) ? "= 1" : "<= 1"}`);
    if (own[0].player.captain) rows.push(` captain_${id}: ${sum(own.filter(({ slot }) => captainSlots.has(slot)))} = 1`);
  }
  if (contest.spreadOver) {
    const groups = [...new Set(variables.map(({ player }) => contest.spreadOver!(player)))];
    groups.forEach((group, index) => {
      rows.push(` spread_${index}: ${sum(variables.filter(({ player }) => contest.spreadOver!(player) === group))} <= ${rosterSize(contest) - 1}`);
    });
  }
  rows.push(` salary_cap: ${weighted("salary")} <= ${contest.cap}`);
  if (stage.scoreFloor !== undefined) rows.push(` score_floor: ${weighted("projection")} >= ${stage.scoreFloor}`);
  if (stage.salaryFloor !== undefined) rows.push(` salary_floor: ${weighted("salary")} >= ${stage.salaryFloor}`);
  for (const id of stage.requirePlayers ?? []) rows.push(` keep_${id}: ${playerTerms(id)} >= 1`);
  if (stage.excludeLineup) {
    rows.push(` other_lineup: ${stage.excludeLineup.map(playerTerms).join(" + ") || "0"} <= ${stage.excludeLineup.length - 1}`);
  }
  const binaries = variables.map(({ name }) => ` ${name}`).join("\n");
  const objective = weighted(stage.maximize === "salary" ? "salary" : "projection");
  return { lp: `Maximize\n obj: ${objective}\nSubject To\n${rows.join("\n")}\nBinary\n${binaries}\nEnd\n`, variables };
}

export function classifySolveResult(
  status: string,
  columns: Record<string, number | { Primal?: number }> | undefined,
  variables: ReturnType<typeof buildLp>["variables"],
  contest: Contest = CONTESTS.nba,
): { kind: "success"; result: SolveResult } | { kind: "infeasible"; detail: string } {
  const normalized = status.toLowerCase();
  if (normalized.includes("infeasible") || normalized.includes("unbounded")) {
    return { kind: "infeasible", detail: contest.infeasible };
  }
  if (!normalized.includes("optimal")) throw new Error(`HiGHS returned ${status || "an unknown status"}.`);
  const solution = decodeSolution(columns ?? {}, variables, contest);
  if (!solution) throw new Error("HiGHS reported an optimal solve, but the lineup could not be validated.");
  return { kind: "success", result: solution };
}

export function decodeSolution(
  columns: Record<string, number | { Primal?: number }>,
  variables: ReturnType<typeof buildLp>["variables"],
  contest: Contest = CONTESTS.nba,
): SolveResult | null {
  const chosen = variables.filter(({ name }) => {
    const value = columns[name];
    return (typeof value === "number" ? value : value?.Primal ?? 0) > 0.5;
  });
  const size = rosterSize(contest);
  if (chosen.length !== size) return null;
  const objective = chosen.reduce((sum, { value }) => sum + value.projection, 0);
  const salary = chosen.reduce((sum, { value }) => sum + value.salary, 0);
  if (salary > contest.cap || new Set(chosen.map(({ player }) => player.id)).size !== size) return null;
  return { picks: chosen.map(({ player, slot }) => ({ player, slot })), objective, salary, status: "optimal" };
}


const byCodeUnit = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

export type HighsSolve = (lp: string) => { Status: string; Columns?: object };

/**
 * Solve for the best score, then the highest total salary among lineups tied on score,
 * then the lineup holding the lowest player IDs among those tied on both (GLOSSARY.md,
 * "Lineup tie-break"). Each stage pins the earlier stages, so the score objective is never perturbed.
 * Player IDs compare by UTF-16 code unit, which matches Python's code-point order for ASCII/BMP IDs.
 * A contest with `tiesEndAtSalary` stops after the salary stage. Its model lists players in ID order, so the same
 * pool gives the same lineup however its rows arrive.
 * A failed salary stage is reported through `warn` and keeps the best-score lineup.
 */
export function solveLineup(
  players: Player[],
  solve: HighsSolve,
  warn: (message: string) => void = console.warn,
  contest: Contest = CONTESTS.nba,
): ReturnType<typeof classifySolveResult> {
  const pool = contest.tiesEndAtSalary ? [...players].sort((a, b) => byCodeUnit(a.id, b.id)) : players;
  const run = (stage: LpStage) => {
    const { lp, variables } = buildLp(pool, stage, contest);
    const output = solve(lp);
    return classifySolveResult(output.Status, output.Columns as Record<string, { Primal?: number }> | undefined, variables, contest);
  };
  const first = run({});
  if (first.kind !== "success") return first;

  const scoreFloor = first.result.objective - SCORE_TIE_TOLERANCE;
  // The best-score lineup satisfies the pinned score, so this stage is feasible; any other outcome is a failure.
  const bySalary = run({ maximize: "salary", scoreFloor });
  if (bySalary.kind !== "success") warn(`Lineup tie-break salary stage found no lineup (${bySalary.detail}); keeping the best-score lineup.`);
  let best = bySalary.kind === "success" ? bySalary.result : first.result;
  if (contest.tiesEndAtSalary) return { kind: "success", result: best };
  const tied: LpStage = { scoreFloor, salaryFloor: best.salary };

  let ids = new Set(best.picks.map(({ player }) => player.id));
  // Infeasible here means no other lineup ties; HiGHS failures other than infeasible throw from classifySolveResult.
  if (run({ ...tied, excludeLineup: [...ids] }).kind !== "success") return { kind: "success", result: best };

  const candidateIds = [...new Set(buildLp(pool, {}, contest).variables.map(({ player }) => player.id))].sort(byCodeUnit);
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
