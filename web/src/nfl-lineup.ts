import { CONTESTS, type ContestId } from "./contests";
import type { LineupPick, Player, Slot } from "./model";
import { isEdited, tipoffText } from "./nba";
import { nflSlates, slateOf, type NflFile, type NflPlayer, type NflSource, type NflValue } from "./nfl";
import { restoreEdits, saveEdits, storage } from "./personal-state";
import type { LineupPool } from "./useLineupSession";

/** One thing to build a lineup for: the Main slate, one of the other classic slates, or one Showdown game. */
export type NflSlate = {
  /** "main", "mini:" and the slate's name, or "showdown:" and the game. */
  key: string;
  label: string;
  source: NflSource;
  contest: ContestId;
  file: NflFile;
  /** ETR's rows, in step with `players`. */
  rows: NflPlayer[];
  players: Player[];
  /** Why no lineup can be built from these rows, whatever the user changes. */
  problem: string | null;
  /** Changes when the slate's rows do, and only then: edits are saved under it. */
  version: string;
};

export const MAIN_KEY = "main";
export const showdownKey = (game: string) => `showdown:${game}`;
export const miniKey = (name: string) => `mini:${name}`;
export const sourceOf = (key: string): NflSource => (key === MAIN_KEY ? "main" : key.startsWith(miniKey("")) ? "mini" : "showdown");

/** The kickoffs of the slate's rows that have one. */
const kickoffTimes = (name: string, players: NflPlayer[]): number[] =>
  players.filter((row) => slateOf(row) === name).map((row) => Date.parse(text(row.kickoff))).filter((time) => !Number.isNaN(time));

/** The kickoff of the slate's first game; none when no row has a kickoff. */
export const firstKickoff = (name: string, players: NflPlayer[]): number | undefined => {
  const times = kickoffTimes(name, players);
  return times.length ? Math.min(...times) : undefined;
};

/** The kickoff of the slate's last game; none when no row has a kickoff. */
export const lastKickoff = (name: string, players: NflPlayer[]): number | undefined => {
  const times = kickoffTimes(name, players);
  return times.length ? Math.max(...times) : undefined;
};

/** The other slates to offer at `now`, by name: each until its last kickoff, and none whose kickoffs are all unknown. */
export const listedMinis = (players: NflPlayer[], now: number): string[] =>
  nflSlates(players).filter((name) => name !== "" && (lastKickoff(name, players) ?? -Infinity) > now);

/** A game's kickoff, from its first row that has one. */
const kickoffIn = (game: string, players: NflPlayer[]): string | undefined => players.filter((row) => slateOf(row) === game).map((row) => text(row.kickoff)).find(Boolean);

/** Whether the game has kicked off at `now`, the kickoff itself included; a game with no known kickoff has not. */
export const gameStarted = (game: string, players: NflPlayer[], now: number): boolean => {
  const kickoff = kickoffIn(game, players);
  return kickoff !== undefined && Date.parse(kickoff) <= now;
};

/** A game's two teams, alphabetically, when its players come from exactly two; else ETR's own name. */
export function gameName(game: string, players: NflPlayer[] = []): string {
  const teams = [...new Set(players.filter((row) => slateOf(row) === game).map((row) => text(row.team).trim()).filter(Boolean))].sort();
  return teams.length === 2 ? teams.join(" / ") : game || "No slate";
}

/** A slate's name, with a game's kickoff in ET when the file has it: "LAR / SEA · Fri 8:15 PM ET". */
export function gameLabel(game: string, players: NflPlayer[] = []): string {
  const name = gameName(game, players);
  const kickoff = name === (game || "No slate") ? "" : tipoffText(kickoffIn(game, players), { days: true, short: false });
  return kickoff ? `${name} · ${kickoff} ET` : name;
}

/** When the slate's first game kicks off; none when no row of it has a kickoff. Main's rows are the whole file. */
export function slateStart(key: string, players: NflPlayer[]): string | undefined {
  const kind = sourceOf(key);
  const rows = kind === "main" ? players : players.filter((row) => slateOf(row) === key.slice((kind === "mini" ? miniKey("") : showdownKey("")).length));
  const times = rows.map((row) => text(row.kickoff)).filter((time) => !Number.isNaN(Date.parse(time)));
  return times.sort((a, b) => Date.parse(a) - Date.parse(b))[0];
}

const number = (value: NflValue | undefined) => (typeof value === "number" ? value : Number.NaN);
const text = (value: NflValue | undefined) => (typeof value === "string" ? value : "");

/** NFL rows carry no ID. Encoded, so it is also a legal name in the solver's model. */
const idOf = (row: NflPlayer) => [row.player, row.position, row.team].map((part) =>
  text(part).replace(/[^A-Za-z0-9]/g, (char) => `_${char.codePointAt(0)!.toString(36)}_`)).join("__");

function playerOf(row: NflPlayer, id: string, showdown: boolean): Player {
  const [team, position, opponent] = [text(row.team), text(row.position), text(row.opponent).replace(/^@/, "").trim()];
  const captain = { salary: number(row.cpt_salary), projection: number(row.cpt_projection) };
  return {
    id, name: text(row.player), team, positions: position ? [position] : [], salary: number(row.salary), projection: number(row.projection),
    minutes: 0, locked: false, excluded: false,
    ...(showdown ? (Number.isFinite(captain.salary) && Number.isFinite(captain.projection) ? { captainValue: captain } : {})
      : (team && opponent ? { game: [team, opponent].sort().join("@") } : {})),
  };
}

/** FNV-1a over the rows, whatever order they came in. A kickoff or list time is not part of it: a late schedule must not discard the user's edits. */
function hash(rows: NflPlayer[]): string {
  let value = 0x811c9dc5;
  for (const char of rows.map(({ kickoff: _kickoff, updated_at: _updated, ...row }) => JSON.stringify(row)).sort().join("\n")) value = Math.imul(value ^ char.charCodeAt(0), 0x01000193);
  return (value >>> 0).toString(36);
}

export function nflSlate(file: NflFile, key: string): NflSlate {
  const kind = sourceOf(key);
  const showdown = kind === "showdown";
  const game = kind === "main" ? "" : key.slice((showdown ? showdownKey("") : miniKey("")).length);
  const rows = kind === "main" ? file.players : file.players.filter((row) => slateOf(row) === game);
  const seen = new Map<string, number>();
  let duplicate = "";
  const players = rows.map((row) => {
    const id = idOf(row);
    const earlier = seen.get(id) ?? 0;
    seen.set(id, earlier + 1);
    if (earlier) duplicate = text(row.player);
    // "." is encoded out of every ID, so a numbered duplicate can't collide with a real one.
    return playerOf(row, earlier ? `${id}.${earlier}` : id, showdown);
  });
  const problem = duplicate ? `${duplicate} is listed twice with the same position and team, so no lineup can be built.`
    : showdown && !game ? "ETR sent these players without a game, so no lineup can be built."
    : showdown && !players.some((player) => player.captainValue) ? "ETR sent no captain numbers for this game, so no lineup can be built."
    : null;
  return {
    key, label: showdown ? gameLabel(game, file.players) : kind === "mini" ? game : "Main slate", source: file.source, contest: showdown ? "nfl-showdown" : "nfl-main",
    file, rows, players, problem, version: hash(rows),
  };
}

const position = (player: Player) => player.positions[0] ?? "";
const bySalary = (a: Player, b: Player) => b.salary - a.salary || b.projection - a.projection || (a.id < b.id ? -1 : 1);

/**
 * A slot order that stays the same from solve to solve, so two lineups read side by side. Main's FLEX is the one
 * `preferred` had there when that still fits, else the lowest projected of the position with one to spare.
 */
export function arrangeNfl(contest: ContestId, picks: LineupPick[], preferred: LineupPick[]): LineupPick[] {
  const players = picks.map(({ player }) => player);
  const seat = (slot: Slot) => (player: Player): LineupPick => ({ slot, player });
  if (contest === "nfl-showdown") {
    const captain = picks.find(({ slot }) => slot === "CPT")!;
    const rest = players.filter((player) => player !== captain.player).sort((a, b) => b.projection - a.projection || bySalary(a, b));
    return [captain, ...rest.map(seat("FLEX"))];
  }
  const slots = CONTESTS[contest].slots;
  const group = (name: string) => players.filter((player) => position(player) === name).sort(bySalary);
  const spare = group(slots.find((slot) => slot.id !== "FLEX" && group(slot.id).length > slot.count)!.id);
  const before = preferred.find(({ slot }) => slot === "FLEX")?.player.id;
  const flex = spare.find((player) => player.id === before) ?? [...spare].sort((a, b) => a.projection - b.projection)[0];
  return slots.flatMap(({ id }) => (id === "FLEX" ? [seat("FLEX")(flex)] : group(id).filter((player) => player !== flex).map(seat(id))));
}

/**
 * One and a half times, to one decimal, rounding halves up. The first rounding, to thousandths, removes float noise:
 * 22.3 * 1.5 is a hair under 33.45.
 */
const captainTimes = (projection: number) => Math.round(Math.round(projection * 1500) / 100) / 10;

/** The captain's projection follows an edit at one and a half times; an unedited player keeps ETR's own. */
function captainOfEdit(player: Player, source: Player): Player {
  if (!source.captainValue || !isEdited(player, source)) return player;
  return { ...player, captainValue: { salary: source.captainValue.salary, projection: captainTimes(player.projection) } };
}

export function nflPool(slate: NflSlate): LineupPool {
  const key = `nba-sheet:personal:nfl:${encodeURIComponent(slate.key)}:${slate.version}`;
  return {
    contest: slate.contest,
    source: slate.players,
    restore: () => restoreEdits(slate.players, key, slate.version, storage),
    // Only the changed players: a Main slate has hundreds.
    save: (players) => saveEdits(players.filter((player, index) =>
      player.locked || player.excluded || player.captain || isEdited(player, slate.players[index])), key, slate.version, storage),
    arrange: (picks, preferred) => arrangeNfl(slate.contest, picks, preferred),
    derive: captainOfEdit,
    seat: (pick) => (pick.slot === "CPT" && pick.player.captainValue ? { slot: pick.slot, player: { ...pick.player, ...pick.player.captainValue } } : pick),
  };
}
