import { checkVersion, NoPlayersError } from "./load-failure";
/** The dashboard's NFL files (docs/browser-snapshot.md#nfl-files): one per source, built by the uploader. */
export type NflSource = "main" | "mini" | "showdown";
export type NflValue = string | number | null;
export type NflPlayer = Record<string, NflValue>;
export type NflFile = { source: NflSource; time: string; timeKind: "etr_updated_at" | "fetched_at"; players: NflPlayer[] };
export type NflColumn = { key: string; label: string; format: "text" | "money" | "number" | "percent" | "value" };

export const NFL_ROUTES: Record<NflSource, string> = { main: "/api/nfl/main", mini: "/api/nfl/mini", showdown: "/api/nfl/showdown" };
export const NFL_LABELS: Record<NflSource, string> = { main: "Main", mini: "Other slates", showdown: "Showdown" };

const text = (key: string, label: string): NflColumn => ({ key, label, format: "text" });
const num = (key: string, label: string, format: NflColumn["format"] = "number"): NflColumn => ({ key, label, format });

/** Every field each source shows, in desktop column order. Phones stack them (NflTable). */
export const NFL_COLUMNS: Record<NflSource, NflColumn[]> = {
  main: [
    text("player", "Player"), text("position", "Pos"), text("team", "Team"), text("opponent", "Opp"),
    num("salary", "Salary", "money"), num("projection", "Proj"), num("points_per_1k", "Value", "value"),
    num("small_own", "Small own", "percent"), num("large_own", "Large own", "percent"),
    num("floor", "Floor"), num("ceiling", "Ceiling"),
  ],
  // The early, afternoon and Saturday slates: Main's roster with one ownership number and no floor.
  mini: [
    text("player", "Player"), text("position", "Pos"), text("team", "Team"), text("opponent", "Opp"),
    num("salary", "Salary", "money"), num("projection", "Proj"), num("points_per_1k", "Value", "value"),
    num("own", "Own", "percent"), num("ceiling", "Ceiling"),
  ],
  showdown: [
    text("player", "Player"), text("position", "Pos"), text("team", "Team"),
    num("salary", "Salary", "money"), num("projection", "Proj"), num("points_per_1k", "Value", "value"),
    num("total_own", "Total own", "percent"), num("cpt_own", "Captain own", "percent"),
    num("ceiling", "Ceiling"), num("cpt_salary", "Captain salary", "money"), num("cpt_projection", "Captain proj"),
  ],
};

const record = (value: unknown): value is Record<string, unknown> => Boolean(value && typeof value === "object" && !Array.isArray(value));

export function parseNflFile(value: unknown, source: NflSource): NflFile {
  const unknown = "This NFL file is not in a format this page can read.";
  if (!record(value)) throw new Error(unknown);
  checkVersion(value.version, unknown);
  if (String(value.source).toLowerCase() !== source) throw new Error("This NFL file is for another source.");
  if (typeof value.time !== "string" || Number.isNaN(Date.parse(value.time))) throw new Error("This NFL file has no valid time.");
  if (value.time_kind !== "etr_updated_at" && value.time_kind !== "fetched_at") throw new Error("This NFL file has no valid time kind.");
  if (!Array.isArray(value.players)) throw new NoPlayersError("This NFL file has no players.");
  const players = value.players.map((player): NflPlayer => {
    if (!record(player) || typeof player.player !== "string") throw new Error("An NFL player row is not readable.");
    const row: NflPlayer = {};
    for (const { key, format } of NFL_COLUMNS[source]) {
      const cell = player[key];
      if (cell === undefined || cell === null) row[key] = null;
      else if (format === "text" ? typeof cell === "string" : typeof cell === "number" && Number.isFinite(cell)) row[key] = cell as NflValue;
      else throw new Error(`An NFL player row has an unreadable ${key}.`);
    }
    // Optional, and absent from files saved before kickoff times: a game the schedule lacks has none.
    if (typeof player.kickoff === "string" && !Number.isNaN(Date.parse(player.kickoff))) row.kickoff = player.kickoff;
    if (source !== "main") row.slate = typeof player.slate === "string" ? player.slate : null;
    // The time of the list the row came from, for the slate's own freshness.
    if (source === "mini" && typeof player.updated_at === "string" && !Number.isNaN(Date.parse(player.updated_at))) row.updated_at = player.updated_at;
    return row;
  });
  return { source, time: value.time, timeKind: value.time_kind, players };
}

/** Blank stays blank and zero stays zero. Salary is in thousands. */
export function formatNfl(value: NflValue | undefined, format: NflColumn["format"]): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (format === "money") return `$${(value / 1000).toFixed(1)}K`;
  if (format === "percent") return `${value.toFixed(1)}%`;
  return value.toFixed(format === "value" ? 2 : 1);
}

/** ETR marks an away game with a leading "@". */
export function opponentText(opponent: NflValue | undefined): string {
  if (typeof opponent !== "string" || opponent === "") return "";
  return opponent.startsWith("@") ? `@ ${opponent.slice(1).trim()}` : `vs ${opponent}`;
}

/** Whether ETR reports no ownership at all: every row has exactly zero for both fields. Blank is not zero. */
export const ownershipAllZero = (players: NflPlayer[]): boolean =>
  players.length > 0 && players.every((player) => player.total_own === 0 && player.cpt_own === 0);

const POSITION_ORDER = ["QB", "RB", "WR", "TE", "K", "DST"];

/** The positions present, in football order; any other follows, sorted. */
export function nflPositions(players: NflPlayer[]): string[] {
  const rank = (position: string) => (POSITION_ORDER.indexOf(position) + 1 || POSITION_ORDER.length + 1);
  const found = new Set(players.flatMap((player) => (typeof player.position === "string" && player.position ? [player.position] : [])));
  return [...found].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

/** Sorts by one column; blanks go last in either direction. */
export function sortNfl(players: NflPlayer[], key: string, direction: "asc" | "desc"): NflPlayer[] {
  const sign = direction === "asc" ? 1 : -1;
  return [...players].sort((a, b) => {
    const [x, y] = [a[key] ?? null, b[key] ?? null];
    if (x === null && y === null) return 0;
    if (x === null) return 1;
    if (y === null) return -1;
    return sign * (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y)));
  });
}

/** A row's slate; a row ETR sent without one has the blank slate. */
export const slateOf = (player: NflPlayer): string => (typeof player.slate === "string" ? player.slate : "");

/** The slates to pick from, named ones sorted; the blank slate, when some row has no slate, comes last. */
export function nflSlates(players: NflPlayer[]): string[] {
  const all = new Set(players.map(slateOf));
  const named = [...all].filter((slate) => slate !== "").sort();
  return all.has("") ? [...named, ""] : named;
}
