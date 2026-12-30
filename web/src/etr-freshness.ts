import type { EtrCheck } from "./etr-status";

/** The data on screen and, when the pipeline reports them, its checks. */
export type Freshness = {
  /** What `time` is: ETR's own update, when we fetched the file, or another source's update. */
  kind: "etr" | "fetched" | "other";
  time: string;
  /** The time the checks are compared with, where it isn't `time`: a Mini slate has its own list's time. */
  fileTime?: string;
  check?: EtrCheck;
};

/**
 * `overdue` and `failing` are amber; `newer` is a check that saw data the screen doesn't have; `checked` is a check
 * that can't tell; `unknown` claims nothing about checks.
 */
export type CheckState = "unknown" | "ok" | "checked" | "closed" | "newer" | "failing" | "overdue";

export type TimelineRow = { mark: "data" | "ok" | "warn" | "next"; title: string; note?: string; value: string };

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

const eastern = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-US", { ...options, timeZone: "America/New_York" });
const dayOf = eastern({ year: "numeric", month: "numeric", day: "numeric" });
const weekday = eastern({ weekday: "short" });
const monthDay = eastern({ month: "short", day: "numeric" });
const clock = eastern({ hour: "numeric", minute: "2-digit" });

const span = (ms: number) => {
  if (ms < HOUR) return `${Math.max(1, Math.floor(ms / MINUTE))}m`;
  return ms < 48 * HOUR ? `${Math.floor(ms / HOUR)}h` : `${Math.floor(ms / (24 * HOUR))}d`;
};

/** "4:12 PM ET", with the day when it isn't today's. */
function exact(at: number, now: number): string {
  const day = dayOf.format(at) === dayOf.format(now) ? "" : Math.abs(now - at) < 6 * 24 * HOUR ? `${weekday.format(at)} ` : `${monthDay.format(at)}, `;
  return `${day}${clock.format(at)} ET`;
}

/** "12 PM", "12:30 PM", or "Sun 12 PM" when that is more than a day off. */
function resumeAt(at: number, now: number): string {
  const time = clock.format(at).replace(":00", "");
  return at - now > 24 * HOUR ? `${weekday.format(at)} ${time}` : time;
}

const parsed = (time: string | null) => (time === null ? null : Date.parse(time));

/** The time of the newest data the last check saw; null when it can't tell. */
const latestSeen = ({ kind, check }: Freshness) => parsed((kind === "fetched" ? check?.changedAt : check?.updatedAt) ?? null);

/** Whether a successful check has seen data newer than what is on screen. */
export function hasNewer(source: Freshness): boolean {
  const latest = latestSeen(source);
  return Boolean(source.check?.checkedAt) && latest !== null && latest > Date.parse(source.fileTime ?? source.time);
}

function stateOf(source: Freshness, now: number): CheckState {
  const { check } = source;
  if (!check || check.checkedAt === null) return "unknown";
  const due = parsed(check.overdueAt);
  if (due !== null && now > due) return "overdue";
  if (check.checks === "paused" || check.lastResult === "failed") return "failing";
  if (hasNewer(source)) return "newer";
  if (check.checks === "closed") return "closed";
  return latestSeen(source) === null ? "checked" : "ok";
}

const TITLES = { etr: "ETR updated", changed: "Changed", fetched: "Fetched", other: "Updated" };
const NAMES = { etr: "ETR", changed: "Changed", fetched: "Fetched", other: "updated" };
const NOTES: Partial<Record<CheckState, string>> = {
  ok: "Nothing newer",
  newer: "Found a newer version",
  failing: "Later checks failed. ETR may have a newer version.",
  overdue: "No check since. ETR may have a newer version.",
};

export function readFreshness(source: Freshness, now: number): FreshnessReading {
  const { kind, time, check } = source;
  const state = stateOf(source, now);
  // A fetched file can be rebuilt from unchanged content, so the earlier time is when it last changed.
  const changedAt = kind === "fetched" && state !== "unknown" ? parsed(check!.changedAt) : null;
  const named = changedAt === null ? kind : "changed";
  const at = changedAt === null ? Date.parse(time) : Math.min(changedAt, Date.parse(time));
  // Six minutes of difference between clocks is ordinary.
  const age = `${NAMES[named]} ${now - at < -6 * MINUTE ? "age unknown" : `${span(now - at)} ago`}`;
  const rows: TimelineRow[] = [{ mark: "data", title: TITLES[named], note: "The version on screen", value: exact(at, now) }];
  if (state === "unknown") return { state, age, detail: "", rows };

  const checked = Date.parse(check!.checkedAt!);
  const next = parsed(check!.nextCheckAt);
  const amber = state === "failing" || state === "overdue";
  const detail = amber ? `not checked for ${span(now - checked)}`
    : state === "newer" ? "newer version found"
    : state === "closed" ? `checks resume ${next === null ? "next game day" : resumeAt(next, now)}`
    : `checked ${span(now - checked)}`;
  rows.push(
    { mark: amber ? "warn" : state === "newer" || state === "checked" ? "data" : "ok", title: "Last checked", note: NOTES[state], value: exact(checked, now) },
    {
      mark: "next", title: state === "failing" ? "Next try" : "Next check",
      value: next === null ? (state === "closed" ? "next game day" : "not known")
        : next < now ? `was due ${exact(next, now)}` : `about ${exact(next, now)}`,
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
