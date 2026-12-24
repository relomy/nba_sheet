import { useEffect, useRef, useState } from "react";
import type { NflFile, NflSource } from "./nfl";
import { snapshotVersion, type SlateSnapshot } from "./snapshot";

/** The shortest time between two checks. */
export const CHECK_INTERVAL_MS = 60_000;

/** Newer data than what is on screen, and the version of each part of it. */
export type Newer<T> = { data: T; versions: string[] };

export function newerSnapshot(latest: SlateSnapshot, shown: SlateSnapshot): Newer<SlateSnapshot> | null {
  const order = Date.parse(latest.source.updatedAt) - Date.parse(shown.source.updatedAt)
    || Date.parse(latest.capturedAt) - Date.parse(shown.capturedAt);
  return order > 0 ? { data: latest, versions: [snapshotVersion(latest)] } : null;
}

/**
 * A later time is newer. When the two `timeKind`s differ, the times measure different things (ETR's update, or our
 * fetch, which can come long after the update it delivers), so the players must differ too.
 */
export function isNewerNfl(latest: NflFile, shown: NflFile): boolean {
  if (Date.parse(latest.time) <= Date.parse(shown.time)) return false;
  return latest.timeKind === shown.timeKind || JSON.stringify(latest.players) !== JSON.stringify(shown.players);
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
    versions.push(`${source}:${file.timeKind}:${file.time}`);
  }
  return versions.length ? { data, versions } : null;
}

/**
 * Checks for newer data each time the tab becomes visible again. It only reports what it found: showing it is the
 * caller's choice, and the data it hands over is the data the check fetched.
 */
export function useNewerData<Shown, Latest, Data = Latest>({ shown, fetchLatest, pick, now = Date.now }: {
  /** The published data on screen; null while there is none to compare with, which also stops checking. */
  shown: Shown | null;
  /** What is published now, given what the last check found; null when that can't be told. */
  fetchLatest: (previous: Latest | null) => Promise<Latest | null>;
  pick: (latest: Latest, shown: Shown) => Newer<Data> | null;
  now?: () => number;
}): { offer: Data | null; dismiss: () => void } {
  const [latest, setLatest] = useState<Latest | null>(null);
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set());
  const checkedAt = useRef(-Infinity);
  const current = useRef({ shown, fetchLatest, latest, now });
  current.current = { shown, fetchLatest, latest, now };

  useEffect(() => {
    const check = () => {
      const { shown, fetchLatest, latest, now } = current.current;
      if (document.visibilityState !== "visible" || shown === null || now() - checkedAt.current < CHECK_INTERVAL_MS) return;
      checkedAt.current = now();
      void fetchLatest(latest).then((found) => { if (found !== null) setLatest(() => found); });
    };
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, []);

  // Compared on every render with what is on screen now, so a late answer can't offer something stale.
  const newer = latest !== null && shown !== null ? pick(latest, shown) : null;
  const offered = newer && newer.versions.some((version) => !dismissed.has(version)) ? newer : null;
  return {
    offer: offered?.data ?? null,
    dismiss: () => setDismissed((seen) => new Set([...seen, ...(offered?.versions ?? [])])),
  };
}
