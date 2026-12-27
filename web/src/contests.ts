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
  /**
   * Keep the first lineup found with the best score and then the highest salary, without the lowest-player-ID stage.
   * That stage is what makes the Python and browser optimizers agree, so only a contest Python does not build may set it.
   */
  tiesEndAtSalary?: boolean;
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
    infeasible: NFL_INFEASIBLE,
    tiesEndAtSalary: true,
    highs: EXACT,
  },
  "nfl-showdown": {
    slots: [{ id: "CPT", count: 1, captain: true, accepts: onATeam }, { id: "FLEX", count: 5, accepts: onATeam }],
    cap: NFL_CAP,
    // A game has two teams, so two of them is one player from each.
    spreadOver: (player) => player.team,
    infeasible: NFL_INFEASIBLE,
    tiesEndAtSalary: true,
    highs: EXACT,
  },
};

export const rosterSize = (contest: Contest) => contest.slots.reduce((sum, slot) => sum + slot.count, 0);

/** Each place in a lineup, by its slot's name, in order. */
export const slotNames = (contest: Contest) => contest.slots.flatMap((slot) => Array<Slot>(slot.count).fill(slot.id));

/** The salary and projection a player brings to a slot; undefined when they have none for it. */
export const slotValue = (player: Player, slot: ContestSlot): { salary: number; projection: number } | undefined =>
  slot.captain ? player.captainValue : player;
