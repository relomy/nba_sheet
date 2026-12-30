import { useEffect, useMemo, useRef, useState } from "react";
import { checkAnswer } from "./load-failure";
import { stopwatch } from "./stopwatch";

/** The pipeline's record of its ETR checks, from `/api/etr-status` (docs/etr-status.md). */
export type EtrSource = "nba" | "main" | "mini" | "showdown";

export type EtrCheck = {
  /** The last check that succeeded. */
  checkedAt: string | null;
  /** ETR's update time as the last successful check saw it; null for Showdown or when unknown. */
  updatedAt: string | null;
  lastResult: "ok" | "failed" | null;
  checks: "running" | "paused" | "closed";
  nextCheckAt: string | null;
  overdueAt: string | null;
  /** Showdown only: the last fetch with different content. */
  changedAt: string | null;
  /** Set by the page, not the file: the tab is just back, so judge overdue as of when it was hidden. */
  heldAt?: number;
  /** Set by the page, not the file: when it first saw this version (`updatedAt`, Showdown `changedAt`). */
  seenAt?: number;
};

export type EtrStatus = Partial<Record<EtrSource, EtrCheck>>;

const SOURCES: EtrSource[] = ["nba", "main", "mini", "showdown"];
const INTERVAL_MS = 60_000;

const record = (value: unknown): value is Record<string, unknown> => Boolean(value && typeof value === "object" && !Array.isArray(value));
const isTime = (value: unknown): value is string | null => value === null || (typeof value === "string" && !Number.isNaN(Date.parse(value)));

/** An entry this page can't read is left out, as an absent one is: it claims nothing. */
function parseCheck(value: unknown): EtrCheck | undefined {
  if (!record(value)) return;
  const { checkedAt, updatedAt = null, lastResult, checks, nextCheckAt, overdueAt, changedAt } = value;
  if (!isTime(checkedAt) || !isTime(updatedAt) || !isTime(nextCheckAt) || !isTime(overdueAt) || !isTime(changedAt)) return;
  if (lastResult !== "ok" && lastResult !== "failed" && lastResult !== null) return;
  if (checks !== "running" && checks !== "paused" && checks !== "closed") return;
  return { checkedAt, updatedAt, lastResult, checks, nextCheckAt, overdueAt, changedAt };
}

export function parseEtrStatus(value: unknown): EtrStatus {
  if (!record(value) || value.version !== 1 || !record(value.sources)) throw new Error("The ETR status is not in a format this page can read.");
  const sources = value.sources;
  return Object.fromEntries(SOURCES.flatMap((name) => {
    const check = parseCheck(sources[name]);
    return check ? [[name, check]] : [];
  }));
}

/**
 * The status, read again about once a minute while the tab is visible. A read that fails, or finds nothing, keeps the
 * last one, which then ages into overdue. Until the first read after the tab comes back settles, each entry carries
 * when it was hidden.
 */
export function useEtrStatus(): EtrStatus {
  const [status, setStatus] = useState<EtrStatus>({});
  const [heldAt, setHeldAt] = useState<number>();
  /** When each source's versions were first read. */
  const firstSeen = useRef(new Map<string, number>());
  useEffect(() => {
    let stopped = false;
    let pending = false;
    let sinceRead: (() => number) | undefined;
    const read = async () => {
      // Half the interval, so a timer that fires a little early still reads.
      if (document.visibilityState !== "visible" || pending || (sinceRead && sinceRead() < INTERVAL_MS / 2)) return;
      pending = true;
      sinceRead = stopwatch();
      try {
        const response = await fetch("/api/etr-status", { signal: AbortSignal.timeout(10_000) });
        // Nothing has been uploaded yet.
        if (response.status === 404) return;
        checkAnswer(response);
        const next = parseEtrStatus(await response.json());
        for (const [name, check] of Object.entries(next)) {
          const version = check.updatedAt ?? check.changedAt;
          if (version === null) continue;
          const key = `${name} ${Date.parse(version)}`;
          check.seenAt = firstSeen.current.get(key) ?? Date.now();
          firstSeen.current.set(key, check.seenAt);
        }
        if (!stopped) setStatus(next);
      } catch (caught) {
        console.error("ETR_STATUS_LOAD_FAILED", caught);
      } finally {
        pending = false;
        if (!stopped && document.visibilityState === "visible") setHeldAt(undefined);
      }
    };
    void read();
    const timer = setInterval(() => void read(), INTERVAL_MS);
    const returned = () => {
      if (document.visibilityState !== "visible") return setHeldAt((held) => held ?? Date.now());
      void read();
      // No read was needed: what is held is current.
      if (!pending) setHeldAt(undefined);
    };
    document.addEventListener("visibilitychange", returned);
    return () => { stopped = true; clearInterval(timer); document.removeEventListener("visibilitychange", returned); };
  }, []);
  return useMemo(() => heldAt === undefined ? status
    : Object.fromEntries(Object.entries(status).map(([name, check]) => [name, { ...check, heldAt }])), [status, heldAt]);
}
