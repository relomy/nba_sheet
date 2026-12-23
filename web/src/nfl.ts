/** The dashboard's NFL files (docs/browser-snapshot.md#nfl-files): one per source, built by the uploader. */
export type NflSource = "main" | "showdown";
export type NflValue = string | number | null;
export type NflPlayer = Record<string, NflValue>;
export type NflFile = { source: NflSource; time: string; timeKind: "etr_updated_at" | "fetched_at"; players: NflPlayer[] };
/** `short` is the heading shown on phones; `label` stays the accessible name. */
export type NflColumn = { key: string; label: string; format: "text" | "money" | "number" | "percent"; wide?: boolean; short?: string };

export const NFL_ROUTES: Record<NflSource, string> = { main: "/api/nfl/main", showdown: "/api/nfl/showdown" };
export const NFL_LABELS: Record<NflSource, string> = { main: "Main", showdown: "Showdown" };

const text = (key: string, label: string, wide = true): NflColumn => ({ key, label, format: "text", wide });
const num = (key: string, label: string, format: NflColumn["format"] = "number"): NflColumn => ({ key, label, format });

// The player, salary, projection, points per $1k and ownership come first: they are what a phone shows without scrolling.
export const NFL_COLUMNS: Record<NflSource, NflColumn[]> = {
  main: [
    { key: "player", label: "Player", format: "text" }, text("position", "Pos"), text("team", "Team"), text("opponent", "Opp"),
    num("salary", "Salary", "money"), num("projection", "Proj"), num("points_per_1k", "Pts/$1k"),
    { ...num("small_own", "Small own", "percent"), short: "Sm own" }, { ...num("large_own", "Large own", "percent"), short: "Lg own" },
    num("floor", "Floor"), num("ceiling", "Ceiling"),
  ],
  showdown: [
    { key: "player", label: "Player", format: "text" }, text("position", "Pos"), text("team", "Team"),
    num("salary", "Salary", "money"), num("projection", "Proj"), num("points_per_1k", "Pts/$1k"),
    { ...num("total_own", "Total own", "percent"), short: "Own" }, num("cpt_own", "CPT own", "percent"),
    num("ceiling", "Ceiling"), num("cpt_salary", "CPT salary", "money"), num("cpt_projection", "CPT proj"),
  ],
};

const record = (value: unknown): value is Record<string, unknown> => Boolean(value && typeof value === "object" && !Array.isArray(value));

export function parseNflFile(value: unknown, source: NflSource): NflFile {
  if (!record(value) || value.version !== 1) throw new Error("This NFL file is not in a format this page can read.");
  if (String(value.source).toLowerCase() !== source) throw new Error("This NFL file is for another source.");
  if (typeof value.time !== "string" || Number.isNaN(Date.parse(value.time))) throw new Error("This NFL file has no valid time.");
  if (value.time_kind !== "etr_updated_at" && value.time_kind !== "fetched_at") throw new Error("This NFL file has no valid time kind.");
  if (!Array.isArray(value.players)) throw new Error("This NFL file has no players.");
  const players = value.players.map((player): NflPlayer => {
    if (!record(player) || typeof player.player !== "string") throw new Error("An NFL player row is not readable.");
    const row: NflPlayer = {};
    for (const { key, format } of NFL_COLUMNS[source]) {
      const cell = player[key];
      if (cell === undefined || cell === null) row[key] = null;
      else if (format === "text" ? typeof cell === "string" : typeof cell === "number" && Number.isFinite(cell)) row[key] = cell as NflValue;
      else throw new Error(`An NFL player row has an unreadable ${key}.`);
    }
    if (source === "showdown") row.slate = typeof player.slate === "string" ? player.slate : null;
    return row;
  });
  return { source, time: value.time, timeKind: value.time_kind, players };
}

const numbers = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

/** Blank stays blank and zero stays zero. */
export function formatNfl(value: NflValue | undefined, format: NflColumn["format"]): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (format === "money") return `$${numbers.format(value)}`;
  if (format === "percent") return `${numbers.format(value)}%`;
  return numbers.format(value);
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
