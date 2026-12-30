import { useCallback, useEffect, useRef, useState } from "react";
import type { NflFile, NflSource } from "./nfl";
import type { SlateSnapshot } from "./snapshot";
import { stopwatch } from "./stopwatch";

/** The shortest time between two checks. */
export const CHECK_INTERVAL_MS = 60_000;

/** Newer data than what is on screen, and the version of each part of it. */
export type Newer<T> = { data: T; versions: string[] };

/** Rows as text, whatever order they came in. */
const rows = (values: unknown[]) => values.map((value) => JSON.stringify(value)).sort();

/** What a snapshot shows, apart from when it was made. */
const snapshotContent = ({ slate, players, recommendation, topLineups }: SlateSnapshot) => JSON.stringify([
  slate, rows(players), rows(recommendation.picks), recommendation.points, recommendation.salary,
  // A Map, which JSON would write as {}.
  topLineups && [topLineups.count, rows([...topLineups.appearances])],
]);
// A Mini row's list time is not content: ETR can save a list again with the same numbers.
const playersContent = (players: NflFile["players"]) => JSON.stringify(rows(players.map(({ updated_at: _updated, ...row }) => row)));
const nflContent = (file: NflFile) => playersContent(file.players);
/** Whether two lots of NFL rows show the same. */
export const sameNflRows = (one: NflFile["players"], other: NflFile["players"]) => playersContent(one) === playersContent(other);

/**
 * Newer means later and different: a pipeline run or a fetch can publish the same data under a later time, and
 * loading that would cost the user their edits for nothing. A version is the content, so dismissing covers it too.
 */
export function newerSnapshot(latest: SlateSnapshot, shown: SlateSnapshot): Newer<SlateSnapshot> | null {
  const order = Date.parse(latest.source.updatedAt) - Date.parse(shown.source.updatedAt)
    || Date.parse(latest.capturedAt) - Date.parse(shown.capturedAt);
  const content = snapshotContent(latest);
  return order > 0 && content !== snapshotContent(shown) ? { data: latest, versions: [content] } : null;
}

export function isNewerNfl(latest: NflFile, shown: NflFile): boolean {
  return Date.parse(latest.time) > Date.parse(shown.time) && nflContent(latest) !== nflContent(shown);
}

/** The later time of data published again with nothing on screen changed; null otherwise. */
export function republishedSnapshot(latest: SlateSnapshot, shown: SlateSnapshot): string | null {
  const later = Date.parse(latest.source.updatedAt) > Date.parse(shown.source.updatedAt);
  return later && snapshotContent(latest) === snapshotContent(shown) ? latest.source.updatedAt : null;
}

export type NflFiles = Partial<Record<NflSource, NflFile>>;
/** What each NFL source has on screen: a file, or null when nothing has been uploaded for it. */
export type NflShown = Partial<Record<NflSource, NflFile | null>>;

export function newerNfl(latest: NflFiles, shown: NflShown): Newer<NflFiles> | null {
  const data: NflFiles = {};
  const versions: string[] = [];
  for (const [source, file] of Object.entries(latest) as [NflSource, NflFile][]) {
    const current = shown[source];
    // Undefined is a source still loading, or one that failed and offers its own Retry.
    if (current === undefined || (current && !isNewerNfl(file, current))) continue;
    data[source] = file;
    versions.push(`${source}:${nflContent(file)}`);
  }
  return versions.length ? { data, versions } : null;
}

/** The files published again under a later time with the same content; null when there are none. */
export function republishedNfl(latest: NflFiles, shown: NflShown): NflFiles | null {
  const same = (Object.entries(latest) as [NflSource, NflFile][]).filter(([source, file]) => {
    const current = shown[source];
    return current && Date.parse(file.time) > Date.parse(current.time) && nflContent(file) === nflContent(current);
  });
  return same.length ? Object.fromEntries(same) : null;
}

/**
 * Checks for newer data when the tab becomes visible again, and about once a minute while `recheck` is set: at once for what is on screen, and for the rest when it
 * next comes on screen. It only reports what it found: showing it is the caller's choice, and the data it hands over
 * is the data the check fetched.
 *
 * `offer` is what a notice should propose; `held` is the same data whether or not the notice was dismissed, and
 * `take` hands it over to be shown.
 */
export function useNewerData<Shown, Latest, Data = Latest>({ shown, fetchLatest, pick, recheck, onLatest }: {
  /** The published data on screen; null while there is none to compare with, which also stops checking. */
  shown: Shown | null;
  /** What is published now, given what the last check found; null when that can't be told. */
  fetchLatest: (previous: Latest | null) => Promise<Latest | null>;
  pick: (latest: Latest, shown: Shown) => Newer<Data> | null;
  /** Something says newer data exists than is on screen. */
  recheck?: boolean;
  /** Told what the checks found and what is on screen, after each render; it must be safe to repeat. */
  onLatest?: (latest: Latest, shown: Shown) => void;
}): {
  offer: Data | null;
  held: Data | null;
  /** How often `take` has handed data over. */
  loads: number;
  /** When the tab was hidden, until a check after its return settles: `held` is only as of then. */
  heldAt?: number;
  take: () => Data | null;
  dismiss: () => void;
  fetched: () => void;
} {
  const [latest, setLatest] = useState<Latest | null>(null);
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set());
  const [loads, setLoads] = useState(0);
  const [heldAt, setHeldAt] = useState<number>();
  const sinceCheck = useRef<() => number>(undefined);
  /** Whether the tab has been away since this data was last fetched or checked. */
  const due = useRef(false);
  const current = useRef({ shown, fetchLatest, latest });
  current.current = { shown, fetchLatest, latest };

  const check = useCallback(() => {
    const { shown, fetchLatest, latest } = current.current;
    if (!due.current || document.visibilityState !== "visible" || shown === null || (sinceCheck.current && sinceCheck.current() < CHECK_INTERVAL_MS)) return;
    due.current = false;
    sinceCheck.current = stopwatch();
    void fetchLatest(latest).then((found) => {
      if (found !== null) setLatest(() => found);
      if (document.visibilityState === "visible") setHeldAt(undefined);
    });
  }, []);

  useEffect(() => {
    const returned = () => {
      if (document.visibilityState !== "visible") return setHeldAt((held) => held ?? Date.now());
      due.current = true;
      check();
    };
    document.addEventListener("visibilitychange", returned);
    return () => document.removeEventListener("visibilitychange", returned);
  }, [check]);

  useEffect(() => {
    if (!recheck) return;
    const ask = () => { due.current = true; check(); };
    ask();
    // More often than the pace `check` keeps, so a timer a little early doesn't lose a whole minute.
    const timer = setInterval(ask, CHECK_INTERVAL_MS / 6);
    return () => clearInterval(timer);
  }, [recheck, check]);

  const onScreen = shown !== null;
  useEffect(() => { if (onScreen) check(); }, [onScreen, check]);

  // Compared on every render with what is on screen now, so a late answer can't offer something stale.
  const newer = latest !== null && shown !== null ? pick(latest, shown) : null;
  const offered = newer && newer.versions.some((version) => !dismissed.has(version)) ? newer : null;
  useEffect(() => { if (latest !== null && shown !== null) onLatest?.(latest, shown); });
  return {
    offer: offered?.data ?? null,
    held: newer?.data ?? null,
    loads,
    heldAt,
    take: () => {
      if (newer) setLoads((count) => count + 1);
      return newer?.data ?? null;
    },
    fetched: () => { due.current = false; setHeldAt(undefined); },
    dismiss: () => setDismissed((seen) => new Set([...seen, ...(offered?.versions ?? [])])),
  };
}
