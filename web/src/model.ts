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
  ownership?: number;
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

// DraftKings salaries are multiples of 100, so thousands with one decimal lose nothing; anything else keeps its full figure.
export const shortMoney = (value: number) => value > 0 && value % 100 === 0 ? `$${(value / 1000).toFixed(1)}K` : money(value);


export const poolFingerprint = (players: Player[]) =>
  players.map(({ id, projection, locked, excluded }) => `${id}:${projection}:${locked ? 1 : 0}:${excluded ? 1 : 0}`).join("|");

export const updatePlayer = (players: Player[], id: string, update: Partial<Player>): Player[] =>
  players.map((player) => player.id === id ? { ...player, ...update } : player);

export const resetProjections = (players: Player[], original: Player[]): Player[] =>
  players.map((player) => ({ ...player, projection: original.find((item) => item.id === player.id)!.projection }));

export const resetEdits = (original: Player[]): Player[] =>
  original.map((player) => ({ ...player, locked: false, excluded: false }));
