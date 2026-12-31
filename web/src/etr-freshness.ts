import type { EtrCheck } from "./etr-status";
import { eastern } from "./nba";
import type { NflStamp } from "./NflSlateDetails";

/** The data on screen and, when the pipeline reports them, its checks. */
export type Freshness = {
  /** What `time` is: ETR's own update, when we fetched the file, or another source's update. */
  kind: "etr" | "fetched" | "other";
  time: string;
  /** The time the checks are compared with, where it isn't `time`: a Mini slate has its own list's time. */
  fileTime?: string;
  check?: EtrCheck;
  /**
   * Newer data the page has fetched for what is on screen. `time` is that data's own, as `time` above is this one's;
   * `name` names the Load button and `load` puts the data on screen.
   */
  held?: { time: string; name: string; load: () => void };
  /** The time of a newer file the page holds that has nothing for what is on screen: nothing to wait for up to then. */
  coveredTo?: string;
  /** As `EtrCheck.heldAt`, for the reads of the data itself. */
  dataHeldAt?: number;
  /** NFL is checked a few times a day, so its "closed" is the ordinary gap between checks, not quiet hours. */
  sparse?: boolean;
};

/**
 * `overdue`, `failing` and `delayed` are amber. `ready` is newer data the page holds, whether or not a check has seen
 * newer still; `waiting` and `delayed` are newer data a check saw that the page can't load yet. `checked` is a check that can't tell; `unknown` claims nothing about
 * checks.
 */
export type CheckState = "unknown" | "ok" | "checked" | "closed" | "waiting" | "ready" | "delayed" | "failing" | "overdue";

export type TimelineRow = {
  mark: "data" | "ok" | "warn" | "next" | "new";
  title: string;
  note?: string;
  value: string;
  load?: { label: string; run: () => void };
};

export type FreshnessReading = {
  state: CheckState;
  /** "ETR 2h ago" */
  age: string;
  /** "checked 3m", or nothing when unknown. */
  detail: string;
  rows: TimelineRow[];
};

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
/** How long newer data may take to be published before the page says so. */
const DELAYED_AFTER = 30 * MINUTE;

const dayOf = eastern({ year: "numeric", month: "numeric", day: "numeric" });
const weekday = eastern({ weekday: "short" });
const monthDay = eastern({ month: "short", day: "numeric" });
const clock = eastern({ hour: "numeric", minute: "2-digit" });

const span = (ms: number) => {
  if (ms < HOUR) return `${Math.max(1, Math.floor(ms / MINUTE))}m`;
  return ms < 48 * HOUR ? `${Math.floor(ms / HOUR)}h` : `${Math.floor(ms / (24 * HOUR))}d`;
};

/** ET calendar days from `now`'s to `at`'s. */
function daysFrom(now: number, at: number): number {
  const number = (time: number) => {
    const [month, day, year] = dayOf.format(time).split("/").map(Number);
    return Date.UTC(year!, month! - 1, day) / (24 * HOUR);
  };
  return number(at) - number(now);
}

/** "4:12 PM ET", with the day when it isn't today's: the weekday within six days, else the date. */
function exact(at: number, now: number): string {
  const days = Math.abs(daysFrom(now, at));
  const day = days === 0 ? "" : days <= 6 ? `${weekday.format(at)} ` : `${monthDay.format(at)}, `;
  return `${day}${clock.format(at)} ET`;
}

/** "12 PM" or "12:30 PM" today, "Thu 6 PM" within six days, "Sep 9" beyond. */
function resumeAt(at: number, now: number): string {
  const days = daysFrom(now, at);
  if (days > 6) return monthDay.format(at);
  const time = clock.format(at).replace(":00", "");
  return days !== 0 ? `${weekday.format(at)} ${time}` : time;
}

const parsed = (time: string | null) => (time === null ? null : Date.parse(time));

/** NBA's data as the line reads it: only ETR's snapshots have checks. */
export function nbaFreshness({ name, updatedAt }: { name: string; updatedAt: string }, check?: EtrCheck): Freshness {
  return name === "ETR" ? { kind: "etr", time: updatedAt, check } : { kind: "other", time: updatedAt };
}

/** When the data on screen is from, for a shared image, which outlives any "2h ago". Nothing when the time can't be read. */
export function projectionsText({ kind, time }: Freshness): string | undefined {
  const at = Date.parse(time);
  if (Number.isNaN(at)) return;
  // Some browsers put a narrow space before PM, which the image's font may not have.
  return `Projections ${kind === "fetched" ? "fetched" : "updated"} ${monthDay.format(at)}, ${clock.format(at).replace("\u202f", " ")} ET`;
}

/** A file of NFL data as the line reads it. `fileTime`: see `Freshness`. */
export function nflFreshness({ time, timeKind }: NflStamp, check?: EtrCheck, fileTime?: string): Freshness {
  return { kind: timeKind === "etr_updated_at" ? "etr" : "fetched", time, fileTime, check, sparse: true };
}

/** The time of the newest data the last check saw; null when it can't tell. */
const latestSeen = ({ kind, check }: Freshness) => parsed((kind === "fetched" ? check?.changedAt : check?.updatedAt) ?? null);

/** Whether a successful check has seen data newer than what is on screen. */
export function hasNewer(source: Freshness): boolean {
  const latest = latestSeen(source);
  return Boolean(source.check?.checkedAt) && latest !== null && latest > Date.parse(source.coveredTo ?? source.fileTime ?? source.time);
}

/** Whether newer data a check saw has stayed unpublished too long, judged as of the last fresh reads. */
function isDelayed({ check, dataHeldAt }: Freshness, now: number): boolean {
  const asOf = Math.min(now, check!.heldAt ?? now, dataHeldAt ?? now);
  return check!.seenAt !== undefined && asOf - check!.seenAt >= DELAYED_AFTER;
}

function stateOf(source: Freshness, now: number): CheckState {
  const { check } = source;
  const ready = source.held !== undefined;
  // A check this far in the future means the device's clock is behind, so nothing about checks can be judged.
  if (!check || check.checkedAt === null || Date.parse(check.checkedAt) - now > 5 * MINUTE) return ready ? "ready" : "unknown";
  const due = parsed(check.overdueAt);
  if (due !== null && (check.heldAt ?? now) > due) return "overdue";
  if (check.checks === "paused" || check.lastResult === "failed") return "failing";
  if (ready) return "ready";
  if (hasNewer(source)) return isDelayed(source, now) ? "delayed" : "waiting";
  if (check.checks === "closed") {
    const next = parsed(check.nextCheckAt);
    // A sparse source with its next check this week is up to date as far as anyone can be.
    if (!source.sparse || next === null || daysFrom(now, next) > 6) return "closed";
  }
  return latestSeen(source) === null ? "checked" : "ok";
}

const TITLES = { etr: "ETR updated", changed: "Changed", fetched: "Fetched", other: "Updated" };
const NAMES = { etr: "ETR", changed: "Changed", fetched: "Fetched", other: "updated" };
// Showdown has no ETR update time, only when its content changed or when it was fetched.
const NEWER_TITLES = { etr: "New from ETR", changed: "Changed again", fetched: "Fetched again", other: "Updated again" };
const NOTES: Partial<Record<CheckState, string>> = {
  ok: "Nothing newer",
  failing: "Later checks failed. ETR may have a newer version.",
  overdue: "No check since. ETR may have a newer version.",
};
const NEWER_NOTES: Partial<Record<CheckState, string>> = {
  waiting: "On the way. You'll be able to load it here, no refresh needed.",
  delayed: "Taking longer than usual. You'll be able to load it here, no refresh needed.",
};
const DETAILS: Partial<Record<CheckState, string>> = { waiting: "update on the way", ready: "update ready", delayed: "update delayed" };

/** The row for newer data than what is on screen; none when nothing newer can be promised or loaded. */
function newerRow(source: Freshness, state: CheckState, judged: boolean, now: number): TimelineRow | undefined {
  const { kind, held } = source;
  // Failing or overdue, only data already here is worth naming: nothing says more is coming.
  if (!(state === "waiting" || state === "delayed" || held)) return;
  const named = kind === "fetched" && judged && hasNewer(source) ? "changed" : kind;
  // Data can be published again on the same ETR time, with a lineup solved anew: ETR has nothing new then.
  const rebuilt = held !== undefined && Date.parse(held.time) <= Date.parse(source.time);
  return {
    mark: state === "delayed" ? "warn" : "new",
    title: rebuilt ? `Updated ${held.name}` : NEWER_TITLES[named],
    note: held ? "Ready to load." : NEWER_NOTES[state],
    // Beside a Load, the time of what it loads, though a check may have seen newer still.
    value: exact(held ? Date.parse(held.time) : latestSeen(source)!, now),
    load: held && { label: `Load the newer ${held.name}`, run: held.load },
  };
}

export function readFreshness(source: Freshness, now: number): FreshnessReading {
  const { kind, time, check } = source;
  const state = stateOf(source, now);
  // Nothing about checks can be read from a status that can't be judged.
  const judged = Boolean(check?.checkedAt) && Date.parse(check!.checkedAt!) - now <= 5 * MINUTE;
  // A fetched file can be rebuilt from unchanged content, so the earlier time is when it last changed.
  const changedAt = kind === "fetched" && judged ? parsed(check!.changedAt) : null;
  const named = changedAt === null ? kind : "changed";
  const at = changedAt === null ? Date.parse(time) : Math.min(changedAt, Date.parse(time));
  // Six minutes of difference between clocks is ordinary.
  const age = `${NAMES[named]} ${now - at < -6 * MINUTE ? "age unknown" : `${span(now - at)} ago`}`;
  const newer = newerRow(source, state, judged, now);
  const onScreen: TimelineRow = newer
    ? { mark: "data", title: "On screen", value: exact(at, now) }
    : { mark: "data", title: TITLES[named], note: "The version on screen", value: exact(at, now) };
  const rows = newer ? [newer, onScreen] : [onScreen];
  if (!judged) return { state, age, detail: DETAILS[state] ?? "", rows };

  const checked = Date.parse(check!.checkedAt!);
  const next = parsed(check!.nextCheckAt);
  const amber = state === "failing" || state === "overdue";
  // Closed can follow a check that couldn't tell; only one that saw nothing newer earns the green mark and its note.
  const outcome = state === "closed" && latestSeen(source) !== null ? "ok" : state;
  const detail = amber ? `not checked for ${span(now - checked)}`
    : state === "closed" ? `checks resume ${next === null ? "next game day" : resumeAt(next, now)}`
    : DETAILS[state] ?? `checked ${span(now - checked)}`;
  rows.push(
    { mark: amber ? "warn" : outcome === "ok" ? "ok" : "data", title: "Last checked", note: NOTES[outcome], value: exact(checked, now) },
    {
      mark: "next", title: state === "failing" ? "Next try" : "Next check",
      value: next === null ? (state === "closed" ? "next game day" : "not known")
        : next >= now ? `about ${exact(next, now)}`
        // Checks usually run on time and haven't been uploaded yet; only an overdue one was missed.
        : state === "overdue" ? `was due ${exact(next, now)}` : "any minute",
    },
  );
  return { state, age, detail, rows };
}

/** The warning above the page for data that may be the wrong slate, or whose age this device can't work out. */
export function oldDataWarning(updatedAt: string, now: number): { tone: "warn" | "bad"; advice: string } | null {
  const age = now - Date.parse(updatedAt);
  if (age < -6 * MINUTE) return { tone: "warn", advice: "The data's time is ahead of this device's clock, so its age can't be worked out." };
  return age > 24 * HOUR ? { tone: "bad", advice: "This data is over a day old. Check the slate before you use it." } : null;
}
