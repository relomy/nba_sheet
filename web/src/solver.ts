import type { LineupPick, Player, Slot } from "./model";
import { eligible, SLOTS } from "./model";

export type SolveInput = { players: Player[]; requestId: string };
export type SolveResult = { picks: LineupPick[]; objective: number; salary: number; status: "optimal" };

export function buildLp(players: Player[]): { lp: string; variables: { name: string; player: Player; slot: Slot }[] } {
  if (players.some((player) => player.locked && (player.excluded || player.projection <= 0))) {
    throw new Error("Locked players need a positive projection and cannot be excluded.");
  }
  const candidates = players.filter((player) => !player.excluded && player.projection > 0 && Number.isFinite(player.projection));
  const variables = candidates.flatMap((player) => SLOTS.filter((slot) => eligible(player, slot)).map((slot) => ({
    name: `x_${player.id}_${slot}`,
    player,
    slot,
  })));
  if (candidates.some((player) => player.locked && !variables.some((variable) => variable.player.id === player.id))) {
    throw new Error("A locked player has no eligible roster slot.");
  }

  const objective = variables.map(({ name, player }) => `${player.projection} ${name}`).join(" + ") || "0";
  const rows: string[] = [];
  for (const slot of SLOTS) {
    const terms = variables.filter((variable) => variable.slot === slot).map(({ name }) => name);
    rows.push(` slot_${slot}: ${terms.join(" + ") || "0"} = 1`);
  }
  for (const player of candidates) {
    const terms = variables.filter((variable) => variable.player.id === player.id).map(({ name }) => name);
    if (terms.length) rows.push(` player_${player.id}: ${terms.join(" + ")} ${player.locked ? "= 1" : "<= 1"}`);
  }
  rows.push(` salary_cap: ${variables.map(({ name, player }) => `${player.salary} ${name}`).join(" + ") || "0"} <= 50000`);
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

