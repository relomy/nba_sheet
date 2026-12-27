import { eligible, money, SLOTS, type LineupPick, type Player, type Slot } from "./model";
import type { SlateSnapshot } from "./snapshot";

/** Whether the user's projection differs from the source's. */
// Object.is, so an NFL player with no projection is not forever edited.
export const isEdited = (player: Player, source: Player) => !Object.is(player.projection, source.projection);

/** Which columns a table shows beyond the fixed ones. Judged on a whole pool, so filtering never changes them. */
export const optionalColumns = (players: Player[]) => ({
  minutes: players.some((player) => player.minutes !== 0),
  ownership: players.some((player) => player.ownership !== undefined),
});

/** The lineup as spreadsheet text, tab-separated. */
export function clipboardText(picks: LineupPick[]): string {
  const rows = picks.map(({ slot, player }) => `${slot}\t${player.name}\t${player.team}\t${player.positions.join("/")}\t${money(player.salary)}\t${player.projection.toFixed(1)}`);
  return `Slot\tPlayer\tTeam\tEligible\tSalary\tProjection\n${rows.join("\n")}`;
}

export function csvText(picks: LineupPick[]): string {
  return ["Slot,Player,Team,Eligibility,Salary,Projection", ...picks.map(({ slot, player }) => [slot, player.name, player.team, player.positions.join("/"), player.salary, player.projection].map((value) => `"${String(value).replaceAll('"', '""')}"`).join(","))].join("\n");
}

export const totalPoints = (picks: LineupPick[]) => picks.reduce((sum, { player }) => sum + player.projection, 0);
export const totalSalary = (picks: LineupPick[]) => picks.reduce((sum, { player }) => sum + player.salary, 0);

/** The lineup with each player's current projection, lock and exclusion. */
export const withCurrent = (picks: LineupPick[], byId: ReadonlyMap<string, Player>): LineupPick[] =>
  picks.map(({ slot, player }) => ({ slot, player: byId.get(player.id) ?? player }));

export const inSlotOrder = (picks: LineupPick[]) => [...picks].sort((a, b) => (SLOTS as readonly Slot[]).indexOf(a.slot) - (SLOTS as readonly Slot[]).indexOf(b.slot));

/**
 * The same players, legally re-seated so as many as possible keep the slot they have in `preferred`.
 * Which slot the solver gives a player carries no meaning, and moving them would hide what changed.
 */
export function arrangeSlots(picks: LineupPick[], preferred: LineupPick[]): LineupPick[] {
  const wanted = new Map(preferred.map(({ slot, player }) => [player.id, slot]));
  const players = picks.map(({ player }) => player);
  const seated: Player[] = [];
  let best = picks;
  let bestKept = -1;
  const seat = (index: number, kept: number) => {
    if (kept + SLOTS.length - index <= bestKept) return;
    if (index === SLOTS.length) {
      bestKept = kept;
      best = seated.map((player, at) => ({ slot: SLOTS[at] as Slot, player }));
      return;
    }
    for (const player of players) {
      if (seated.includes(player) || !eligible(player, SLOTS[index])) continue;
      seated.push(player);
      seat(index + 1, kept + (wanted.get(player.id) === SLOTS[index] ? 1 : 0));
      seated.pop();
    }
  };
  if (picks.length === SLOTS.length) seat(0, 0);
  return inSlotOrder(best);
}

export function compareText(mine: LineupPick[], builtIn: LineupPick[], edited: boolean): string {
  const builtInIds = new Set(builtIn.map(({ player }) => player.id));
  const captainOf = (picks: LineupPick[]) => picks.find(({ slot }) => slot === "CPT")?.player.id;
  const same = mine.every(({ player }) => builtInIds.has(player.id));
  const moved = captainOf(mine) !== captainOf(builtIn);
  // NFL Showdown has a captain and six players, NFL Main nine, NBA eight.
  const count = captainOf(mine) ? "six" : mine.length === 9 ? "nine" : "eight";
  if (same && !moved) return `Mine is the same ${count} players as Built-in.`;
  // Compared as displayed, so the difference always agrees with the two totals.
  const tenths = Math.round(totalPoints(mine) * 10) - Math.round(totalPoints(builtIn) * 10);
  const using = edited ? ", using your projections" : "";
  const score = tenths ? `Mine is ${(Math.abs(tenths) / 10).toFixed(1)} points ${tenths > 0 ? "higher" : "lower"}${using}.` : `Mine and Built-in score the same${using}.`;
  return same ? `Same ${count}, new captain. ${score}` : score;
}

/** The next half point up or down: 32.7 goes to 33.0 or 32.5, never to 33.2. */
export function nextHalfPoint(value: number, direction: 1 | -1): number {
  const halves = value * 2;
  return Math.max(0, direction > 0 ? Math.floor(halves + 1e-6) + 1 : Math.ceil(halves - 1e-6) - 1) / 2;
}

/** A projection as the input shows it: exact, with at least one decimal. */
export const editText = (value: number) => (Number(value.toFixed(1)) === value ? value.toFixed(1) : String(value));

export function parseProjection(text: string): number | null {
  const trimmed = text.trim().replace(",", ".");
  return /^(\d+\.?\d*|\.\d+)$/.test(trimmed) ? Number(trimmed) : null;
}

export const valueOf = (player: Player) => (player.salary > 0 ? player.projection / (player.salary / 1000) : undefined);

export type SortKey = "name" | "position" | "salary" | "value" | "projection" | "minutes" | "ownership" | "top" | "above";
export const SORT_LABELS: Record<SortKey, string> = {
  projection: "Projection", salary: "Salary", value: "Points per $1K", ownership: "Ownership", minutes: "Minutes",
  name: "Player", position: "Position", top: "Top lineups", above: "Above price",
};
/** The orders the phone's sort list offers; "above" is only there, and the rest have a desktop column only. */
export const PHONE_SORTS: SortKey[] = ["projection", "salary", "value", "ownership", "above", "minutes", "name"];

/** Players in sorted order, missing values last either way. */
export function sortPlayers(players: Player[], key: SortKey, direction: "asc" | "desc", topLineups?: SlateSnapshot["topLineups"],
  above?: ReadonlyMap<string, number>): Player[] {
  const read = (player: Player): string | number | undefined => {
    if (key === "name") return player.name;
    if (key === "position") return player.positions.join("/");
    if (key === "value") return valueOf(player);
    if (key === "top") return topLineups?.appearances.get(player.id);
    if (key === "above") return above?.get(player.id);
    return player[key];
  };
  const sign = direction === "asc" ? 1 : -1;
  return [...players].sort((a, b) => {
    const [x, y] = [read(a), read(b)];
    if (x === undefined || y === undefined) return Number(x === undefined) - Number(y === undefined);
    return sign * (typeof x === "string" ? x.localeCompare(String(y)) : x - (y as number));
  });
}

const HOUR = 3_600_000;
const eastern = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-US", { ...options, timeZone: "America/New_York" });

export const formatDate = (value: string) => eastern({ dateStyle: "medium" }).format(new Date(value));
export const formatDateTime = (value: string) => `${eastern({ dateStyle: "medium", timeStyle: "short" }).format(new Date(value))} ET`;

/** How old the source is, how loudly to say so, and what to do about it. `banner` puts the advice under the title. */
export function freshness(updatedAt: string, now: number, { midLine = false } = {}): { text: string; level: "ok" | "warning" | "danger"; advice: string; banner?: true } {
  const hours = (now - Date.parse(updatedAt)) / HOUR;
  if (hours < -0.1) return { text: "age unknown", level: "warning", advice: "The data's time is ahead of this device's clock, so its age can't be worked out.", banner: true };
  if (hours > 24) {
    const days = Math.floor(hours / 24);
    return { text: `${days} ${days === 1 ? "day" : "days"} old`, level: "danger", advice: "This data is over a day old. Check the slate before you use it.", banner: true };
  }
  if (hours > 6) return { text: `${Math.round(hours)}h old`, level: "warning", advice: "The source timestamp is several hours old. Check for late news before relying on it." };
  const age = hours >= 1 ? `${Math.floor(hours)}h` : `${Math.max(1, Math.floor(hours * 60))}m`;
  const text = `${midLine ? "updated" : "Updated"} ${age} ago`;
  return { text, level: "ok", advice: "The source timestamp is recent. Confirm player availability before making decisions." };
}

const ET = { timeZone: "America/New_York" } as const;
const etDay = new Intl.DateTimeFormat("en-CA", { ...ET, year: "numeric", month: "2-digit", day: "2-digit" });
const etWeekday = new Intl.DateTimeFormat("en-US", { ...ET, weekday: "short" });
const etHour = new Intl.DateTimeFormat("en-US", { ...ET, hour: "numeric", hourCycle: "h23" });
const etClock = new Intl.DateTimeFormat("en-US", { ...ET, hour: "numeric", minute: "2-digit", hour12: true });

/** Whether the players' tip-offs fall on more than one ET date, so each row has to name its day. */
export const spansDays = (players: ReadonlyArray<{ tipoff?: string }>) =>
  new Set(players.flatMap(({ tipoff }) => tipoff ? [etDay.format(new Date(tipoff))] : [])).size > 1;

/** "7:30 PM" in ET (`7:30p` when short), with the weekday first when the slate spans days; empty when the tip-off is unknown. */
export function tipoffText(tipoff: string | undefined, { days, short }: { days: boolean; short: boolean }): string {
  if (!tipoff) return "";
  const at = new Date(tipoff);
  const parts = etClock.formatToParts(at);
  const part = (type: string) => parts.find((entry) => entry.type === type)!.value;
  const time = `${part("hour")}:${part("minute")}`;
  const period = part("dayPeriod");
  const clock = short ? `${time}${period.slice(0, 1).toLowerCase()}` : `${time} ${period}`;
  return days ? `${etWeekday.format(at)} ${clock}` : clock;
}

/**
 * When a slate starts, as the heading line says it: "Today 4:30 PM" on the current ET date, else "Sun 1:00 PM"; empty
 * when unknown. With `tonight`, a start today from 5 PM ET is "Tonight 8:00 PM". Without `today`, a start today is its
 * clock time alone.
 */
export function startText(start: string | undefined, now: number, { tonight = false, today = true } = {}): string {
  if (!start) return "";
  const at = new Date(start);
  if (etDay.format(at) !== etDay.format(now)) return tipoffText(start, { days: true, short: false });
  const clock = tipoffText(start, { days: false, short: false });
  if (!today) return clock;
  return `${tonight && Number(etHour.format(at)) >= 17 ? "Tonight" : "Today"} ${clock}`;
}
