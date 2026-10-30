import seed from "../fixtures/synthetic-slate.json";
import type { Player } from "./model";

export const slate: Player[] = seed.map((player) => ({
  ...player,
  positions: [...player.positions],
}));
