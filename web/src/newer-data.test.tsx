import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import main from "../fixtures/synthetic-nfl-main.json";
import { CHECK_INTERVAL_MS, isNewerNfl, newerNfl, newerSnapshot, useNewerData } from "./newer-data";
import { parseNflFile, type NflFile } from "./nfl";
import { parseSnapshot } from "./snapshot";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const base = parseSnapshot(example);
const snapshot = (updatedAt: string, capturedAt = base.capturedAt) => ({ ...base, source: { ...base.source, updatedAt }, capturedAt });

describe("a newer NBA snapshot", () => {
  const shown = snapshot("2026-12-18T12:00:00Z", "2026-12-18T12:05:00Z");

  it("has a later source update, or the same one and a later capture", () => {
    expect(newerSnapshot(snapshot("2026-12-18T13:00:00Z", "2026-12-18T12:00:00Z"), shown)).not.toBeNull();
    expect(newerSnapshot(snapshot("2026-12-18T12:00:00Z", "2026-12-18T12:06:00Z"), shown)).not.toBeNull();
  });

  it("is neither the same data nor older data", () => {
    expect(newerSnapshot(snapshot("2026-12-18T07:00:00-05:00", "2026-12-18T12:05:00Z"), shown)).toBeNull();
    expect(newerSnapshot(snapshot("2026-12-18T11:00:00Z", "2026-12-18T13:00:00Z"), shown)).toBeNull();
    expect(newerSnapshot(snapshot("2026-12-18T12:00:00Z", "2026-12-18T12:00:00Z"), shown)).toBeNull();
  });
});

describe("a newer NFL file", () => {
  const held = parseNflFile(main, "main");
  const file = (time: string, timeKind: NflFile["timeKind"] = held.timeKind, players = held.players): NflFile => ({ ...held, time, timeKind, players });
  const later = "2026-12-19T00:00:00Z";
  const earlier = "2026-12-17T00:00:00Z";
  const changed = held.players.slice(1);

  it("has a later time of the same kind", () => {
    expect(isNewerNfl(file(later), held)).toBe(true);
    expect(isNewerNfl(file(held.time), held)).toBe(false);
    expect(isNewerNfl(file(earlier, held.timeKind, changed), held)).toBe(false);
  });

  it("needs different players too when the time kinds differ", () => {
    expect(isNewerNfl(file(later, "fetched_at"), held)).toBe(false);
    expect(isNewerNfl(file(later, "fetched_at", changed), held)).toBe(true);
    expect(isNewerNfl(file(earlier, "fetched_at", changed), held)).toBe(false);
  });

  it("is judged per source, counting a source that had nothing uploaded", () => {
    const newer = newerNfl({ main: file(later), showdown: file(later) }, { main: file(later), showdown: null });
    expect(Object.keys(newer!.data)).toEqual(["showdown"]);
    expect(newerNfl({ showdown: file(later) }, { main: held })).toBeNull();
  });
});

describe("checking when the tab returns", () => {
  const returnToTab = (state: DocumentVisibilityState = "visible") => act(async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
    document.dispatchEvent(new Event("visibilitychange"));
  });
  let clock = 0;
  beforeEach(() => { clock = 0; });
  const start = (fetchLatest: () => Promise<number | null>, initial: number | null = 1) => renderHook(
    ({ shown }) => useNewerData({ shown, fetchLatest, now: () => clock, pick: (latest: number, held: number) => (latest > held ? { data: latest, versions: [String(latest)] } : null) }),
    { initialProps: { shown: initial } });

  it("offers what a check found, at most once a minute, and only when the tab is visible", async () => {
    const fetchLatest = vi.fn(async () => 2);
    const { result } = start(fetchLatest);

    await returnToTab("hidden");
    expect(fetchLatest).not.toHaveBeenCalled();
    await returnToTab();
    expect(result.current.offer).toBe(2);
    clock = CHECK_INTERVAL_MS - 1;
    await returnToTab();
    expect(fetchLatest).toHaveBeenCalledTimes(1);
    clock = CHECK_INTERVAL_MS;
    await returnToTab();
    expect(fetchLatest).toHaveBeenCalledTimes(2);
  });

  it("does not check with nothing published on screen", async () => {
    const fetchLatest = vi.fn(async () => 2);
    start(fetchLatest, null);

    await returnToTab();

    expect(fetchLatest).not.toHaveBeenCalled();
  });

  it("keeps an offer through a failed check", async () => {
    let answer: number | null = 2;
    const { result } = start(async () => answer);
    await returnToTab();

    answer = null;
    clock = CHECK_INTERVAL_MS;
    await returnToTab();

    expect(result.current.offer).toBe(2);
  });

  it("hides a dismissed version until a newer one is published", async () => {
    let answer = 2;
    const { result } = start(async () => answer);
    await returnToTab();

    act(() => result.current.dismiss());
    clock = CHECK_INTERVAL_MS;
    await returnToTab();
    expect(result.current.offer).toBeNull();

    answer = 3;
    clock = 2 * CHECK_INTERVAL_MS;
    await returnToTab();
    expect(result.current.offer).toBe(3);
  });

  it("compares a late answer with what is on screen by then", async () => {
    let answer!: (latest: number) => void;
    const { result, rerender } = start(() => new Promise<number>((done) => { answer = done; }));
    await returnToTab();

    rerender({ shown: 5 });
    await act(async () => answer(2));

    expect(result.current.offer).toBeNull();
  });
});
