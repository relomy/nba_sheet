import type { Viewing } from "./LineupLayout";
import { money, shortMoney, type LineupPick, type Player } from "./model";
import { difference, totalPoints, totalSalary, valueOf } from "./nba";
import { shortName } from "./table-parts";
import type { LineupSession } from "./useLineupSession";

/** What a sport's players show on a shared image, beyond what every sport's do. */
export type ShareSport = {
  name: "NBA" | "NFL";
  /** The second line, piece by piece, and the ownership, for a player in a slot. */
  /** `time` ends the second line: when the player's game starts, in ET. */
  row: (pick: LineupPick) => { sub: string[]; time?: string; ownership?: number };
};

export type ShareRow = {
  slot: string;
  /** The position that gives the slot its colour. */
  position: string;
  name: string;
  /** "J. Surname", for a name too long for its row. */
  short: string;
  sub: string[];
  team: string;
  salary: string;
  value: string;
  ownership?: string;
  projection: string;
  /** Its projection as a share of the lineup's highest, from 0 to 1. */
  share: number;
  locked: boolean;
};

/** Everything a shared image of one lineup says, already in words. */
export type ShareCard = {
  sport: ShareSport["name"];
  /** The salary cap in thousands: "$50K". */
  cap: string;
  /** A dash when a projection is missing, rather than a total of the rest. */
  total: string;
  salary: string;
  /** Absent unless every player has an ownership. */
  owned?: string;
  /** Mine only, and only when both totals are known: Built-in's total, and Mine's difference from it ("−2.1", or "level"). */
  builtIn?: { total: string; difference: string };
  rows: ShareRow[];
  /** A row ends in a time, which the image says once is ET. */
  easternTimes: boolean;
  /** The row with the most points per $1K. */
  best: number;
  /** Mine only, because the user's choices don't shape Built-in: whom they locked and whom they excluded. */
  locked: string[];
  ignored: string[];
  /** When the projections behind it were made: "Projections updated Dec 30, 6:41 PM ET". */
  projections?: string;
};

/** A name in two parts, or null for one that doesn't shorten. A defense's is its team's. */
export const shortOf = ({ name, positions }: Player) => (positions[0] === "DST" ? null : shortName(name));

/** Names as short as they can be and still say who is meant: "Poeltl", "P. Reed", then "Jalen Williams". */
function namesIn(players: Player[]) {
  const forms = (player: Player) => {
    const short = shortOf(player);
    return short ? [short.rest, `${short.initial}. ${short.rest}`] : [];
  };
  const uses = new Map<string, number>();
  for (const player of players) for (const form of forms(player)) uses.set(form, (uses.get(form) ?? 0) + 1);
  return (player: Player) => forms(player).find((form) => uses.get(form) === 1) ?? player.name;
}

/** Every projection that isn't a number as NaN, which carries into any total it is part of. `figure` then shows a dash. */
const sound = (picks: LineupPick[]) => picks.map((pick) =>
  (Number.isFinite(pick.player.projection) ? pick : { ...pick, player: { ...pick.player, projection: Number.NaN } }));
const figure = (value: number | undefined, digits: number) => (value !== undefined && Number.isFinite(value) ? value.toFixed(digits) : "–");

/** The lineup on screen as a shared image shows it. */
export function shareCard({ sport, session, viewing, picks: shown, salaryCap, projections }: {
  sport: ShareSport;
  session: Pick<LineupSession, "players" | "builtIn">;
  viewing: Viewing;
  picks: LineupPick[];
  salaryCap: number;
  projections?: string;
}): ShareCard {
  const { players } = session;
  const [picks, builtIn] = [sound(shown), sound(session.builtIn)];
  const [total, builtInTotal] = [totalPoints(picks), totalPoints(builtIn)];
  const mine = viewing === "mine";
  const byId = new Map(players.map((player) => [player.id, player]));
  const isLocked = ({ id }: Player) => { const held = byId.get(id); return mine && Boolean(held?.locked || held?.captain); };
  const nameOf = namesIn(players);
  const inLineup = picks.map(({ player }) => player);
  const ids = new Set(inLineup.map(({ id }) => id));
  const top = Math.max(0, ...inLineup.map(({ projection }) => projection).filter(Number.isFinite));
  const rows = picks.map((pick): ShareRow & { owned?: number; timed: boolean } => {
    const { slot, player } = pick;
    const { sub, time, ownership } = sport.row(pick);
    const short = shortOf(player);
    return {
      slot, position: player.positions[0] ?? "", name: player.name, short: short ? `${short.initial}. ${short.rest}` : player.name,
      sub: time ? [...sub, time] : sub, timed: Boolean(time), team: player.team, salary: shortMoney(player.salary), value: figure(valueOf(player), 2),
      ownership: ownership === undefined ? undefined : `${ownership.toFixed(1)}%`, owned: ownership,
      projection: figure(player.projection, 1), share: top > 0 && player.projection > 0 ? player.projection / top : 0, locked: isLocked(player),
    };
  });
  const values = inLineup.map((player) => valueOf(player) || 0);
  return {
    sport: sport.name, cap: `$${salaryCap / 1000}K`,
    total: figure(total, 1), salary: money(totalSalary(picks)),
    owned: rows.every(({ owned }) => owned !== undefined) ? `${Math.round(rows.reduce((sum, { owned }) => sum + owned!, 0))}%` : undefined,
    builtIn: mine && builtIn.length && Number.isFinite(total - builtInTotal) ? { total: figure(builtInTotal, 1), difference: difference(picks, builtIn) } : undefined,
    rows: rows.map(({ owned: _owned, timed: _timed, ...row }) => row),
    easternTimes: rows.some(({ timed }) => timed),
    best: values.indexOf(Math.max(...values)),
    // Those in the lineup first, in its order.
    locked: [...inLineup, ...players.filter(({ id }) => !ids.has(id))].filter(isLocked).map(nameOf),
    ignored: mine ? players.filter(({ excluded }) => excluded).map(nameOf) : [],
    projections,
  };
}
