export const SLOTS = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"] as const;
/** A roster slot of any contest (contests.ts). `SLOTS` is NBA's. */
export type Slot = (typeof SLOTS)[number] | "QB" | "RB" | "WR" | "TE" | "FLEX" | "DST" | "CPT";
export type Player = {
  id: string;
  name: string;
  team: string;
  positions: string[];
  salary: number;
  projection: number;
  minutes: number;
  ownership?: number;
  locked: boolean;
  excluded: boolean;
  /** NFL Showdown: must be my captain, which also means in my lineup. */
  captain?: boolean;
  /** NFL Showdown: the salary and projection in the captain slot, when ETR gives both. */
  captainValue?: { salary: number; projection: number };
  /** NBA: when its game starts, as a UTC ISO time; absent when unknown. */
  tipoff?: string;
  /** NFL: the game, the same for both of its teams. */
  game?: string;
};
export type LineupPick = { player: Player; slot: Slot };

export function eligible(player: Player, slot: Slot): boolean {
  if (slot === "G") return player.positions.some((position) => position === "PG" || position === "SG");
  if (slot === "F") return player.positions.some((position) => position === "SF" || position === "PF");
  if (slot === "UTIL") return player.positions.length > 0;
  return player.positions.includes(slot);
}

export const money = (value: number) => `$${value.toLocaleString("en-US")}`;

// DraftKings salaries are multiples of 100, so thousands with one decimal lose nothing; anything else keeps its full figure.
export const shortMoney = (value: number) => value > 0 && value % 100 === 0 ? `$${(value / 1000).toFixed(1)}K` : money(value);


export const updatePlayer = (players: Player[], id: string, update: Partial<Player>): Player[] =>
  players.map((player) => player.id === id ? { ...player, ...update } : player);
