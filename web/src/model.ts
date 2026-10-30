export const SLOTS = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"] as const;
export type Slot = (typeof SLOTS)[number];
export type Player = {
  id: string;
  name: string;
  team: string;
  positions: string[];
  salary: number;
  projection: number;
  minutes: number;
  locked: boolean;
  excluded: boolean;
};
export type LineupPick = { player: Player; slot: Slot };

export function eligible(player: Player, slot: Slot): boolean {
  if (slot === "G") return player.positions.some((position) => position === "PG" || position === "SG");
  if (slot === "F") return player.positions.some((position) => position === "SF" || position === "PF");
  if (slot === "UTIL") return player.positions.length > 0;
  return player.positions.includes(slot);
}

export const money = (value: number) => `$${value.toLocaleString("en-US")}`;

