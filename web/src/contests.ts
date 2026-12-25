import { eligible, SLOTS, type Player, type Slot } from "./model";

export type ContestSlot = {
  /** Unique within its contest. A contest with several of one slot says so in `count`. */
  id: Slot;
  count: number;
  /** Filled with the player's captain salary and projection instead of their own. */
  captain?: boolean;
  accepts: (player: Player) => boolean;
};

export type Contest = {
  slots: ContestSlot[];
  cap: number;
  /** A lineup's players must come from at least two of these groups. */
  spreadOver?: (player: Player) => string;
  /** What to say when no lineup is legal. */
  infeasible: string;
  /** Leaves out players who can be in no best or tied lineup, so the solver has less to search. */
  prune?: (players: Player[]) => Player[];
  /** Extra HiGHS options for this contest's solves. */
  highs?: { mip_rel_gap: number };
};

export type ContestId = "nba" | "nfl-main" | "nfl-showdown";

const NFL_CAP = 50000;
const NFL_INFEASIBLE = "No legal lineup fits these locks and exclusions.";
// HiGHS stops within 0.01% of the best score by default, which is more than two NFL lineups can differ by.
const EXACT = { mip_rel_gap: 0 };

const at = (id: Slot, positions: string[], count = 1): ContestSlot =>
  ({ id, count, accepts: (player) => Boolean(player.game) && player.positions.some((position) => positions.includes(position)) });
const onATeam = (player: Player) => player.team !== "";

export const CONTESTS: Record<ContestId, Contest> = {
  nba: {
    slots: SLOTS.map((slot) => ({ id: slot, count: 1, accepts: (player) => eligible(player, slot) })),
    cap: 50000,
    infeasible: "These locks and exclusions leave no legal eight-player lineup under the $50,000 cap.",
  },
  "nfl-main": {
    slots: [at("QB", ["QB"]), at("RB", ["RB"], 2), at("WR", ["WR"], 3), at("TE", ["TE"]), at("FLEX", ["RB", "WR", "TE"]), at("DST", ["DST"])],
    cap: NFL_CAP,
    spreadOver: (player) => player.game!,
    prune: (players) => undominated(players, CONTESTS["nfl-main"]),
    infeasible: NFL_INFEASIBLE,
    highs: EXACT,
  },
  "nfl-showdown": {
    slots: [{ id: "CPT", count: 1, captain: true, accepts: onATeam }, { id: "FLEX", count: 5, accepts: onATeam }],
    cap: NFL_CAP,
    // A game has two teams, so two of them is one player from each.
    spreadOver: (player) => player.team,
    infeasible: NFL_INFEASIBLE,
    highs: EXACT,
  },
};

// Lineups within this many points of the best score count as tied on score. Keep in sync with
// SCORE_TIE_TOLERANCE in src/nba_sheet/services/implementations/optimizer.py (see GLOSSARY.md, "Lineup tie-break").
// Why 1e-6: projections are quoted to a couple of decimals, so lineup totals that genuinely differ
// differ by about 0.01 or more, thousands of times the tolerance. A slate total is a few hundred
// points, where double-precision summation noise is around 1e-13 and HiGHS's feasibility tolerance
// is 1e-7, so solver noise stays below the tolerance and a real score gap stays above it.
export const SCORE_TIE_TOLERANCE = 1e-6;

export const rosterSize = (contest: Contest) => contest.slots.reduce((sum, slot) => sum + slot.count, 0);

/** The salary and projection a player brings to a slot; undefined when they have none for it. */
export const slotValue = (player: Player, slot: ContestSlot): { salary: number; projection: number } | undefined =>
  slot.captain ? player.captainValue : player;

// The one eligibility rule: the solver, and the Python optimizer's `_is_candidate`, drop everyone else.
export function fills(player: Player, slot: ContestSlot): boolean {
  const value = slotValue(player, slot);
  return !player.excluded && value !== undefined && value.projection > 0 && Number.isFinite(value.projection)
    && Number.isFinite(value.salary) && slot.accepts(player);
}

/**
 * Drops each unlocked player P when two different games each have k eligible players at P's position who cost no more
 * and project more than the score tolerance higher, k being the most places that position can fill. Only for a contest
 * whose variety rule is two games and that has no captain.
 *
 * Why P is then in no best or tied lineup: take a legal lineup with P. It holds at most k - 1 others of the position,
 * so each of the two games has a better player outside it. Swapping one in for P keeps the slots, the cap (no dearer),
 * the locks (P is not locked) and the exclusions (the better player is eligible). It keeps two games too: if the other
 * eight span two, either will do; if they are all from one game, at least one of the two games is another one. The new
 * lineup scores more than the tolerance higher, so the old one is neither best nor tied, and no tie-break stage can
 * choose it. So every best or tied lineup survives, and a pool with any legal lineup keeps one.
 */
function undominated(players: Player[], contest: Contest): Player[] {
  const places = (player: Player) => contest.slots.reduce((sum, slot) => sum + (fills(player, slot) ? slot.count : 0), 0);
  const usable = players.filter((player) => places(player) > 0);
  return players.filter((player) => {
    const k = places(player);
    // An ineligible player is kept for the model to ignore; a locked one must stay whatever they score.
    if (player.locked || k === 0 || player.positions.length !== 1) return true;
    const better = new Map<string, number>();
    let games = 0;
    for (const other of usable) {
      if (other.positions.length !== 1 || other.positions[0] !== player.positions[0]) continue;
      if (other.salary > player.salary || !(other.projection - player.projection > SCORE_TIE_TOLERANCE)) continue;
      const count = (better.get(other.game!) ?? 0) + 1;
      better.set(other.game!, count);
      if (count === k) games += 1;
      if (games === 2) return false;
    }
    return true;
  });
}
