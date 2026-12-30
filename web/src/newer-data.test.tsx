import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import main from "../fixtures/synthetic-nfl-small-main.json";
import { CHECK_INTERVAL_MS, isNewerNfl, newerNfl, newerSnapshot, useNewerData } from "./newer-data";
import { parseNflFile, type NflFile } from "./nfl";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const base = parseSnapshot(example);
const EARLY = "2026-12-18T12:00:00Z";
const LATE = "2026-12-18T13:00:00Z";
const snapshot = (updatedAt: string, capturedAt: string, changes: Partial<SlateSnapshot> = {}): SlateSnapshot =>
  ({ ...base, source: { ...base.source, updatedAt }, capturedAt, ...changes });
const [first, ...others] = base.players;
const changed: Partial<SlateSnapshot> = { players: [{ ...first, projection: first.projection + 1 }, ...others] };

describe("a newer NBA snapshot", () => {
  const shown = snapshot(EARLY, EARLY);
  const offered = (latest: SlateSnapshot) => newerSnapshot(latest, shown) !== null;

  it("has a later source update, or the same one and a later capture, and different content", () => {
    expect(offered(snapshot(LATE, EARLY, changed))).toBe(true);
    const [pick, ...picks] = base.recommendation.picks;
    const spare = base.players.find((player) => !base.recommendation.picks.some((used) => used.player.id === player.id))!;
    expect(offered(snapshot(EARLY, LATE, { recommendation: { ...base.recommendation, picks: [{ ...pick, player: spare }, ...picks] } }))).toBe(true);
  });

  it("sees a change in the top lineups alone", () => {
    const { count, appearances } = base.topLineups!;
    const [id, seen] = [...appearances][0];
    expect(offered(snapshot(LATE, LATE, { topLineups: { count, appearances: new Map([...appearances, [id, seen - 1]]) } }))).toBe(true);
  });

  it("is not the same content under a later time", () => {
    expect(offered(snapshot(EARLY, LATE))).toBe(false);
    expect(offered(snapshot(LATE, EARLY))).toBe(false);
    expect(offered(snapshot(LATE, LATE, { players: [...base.players].reverse() }))).toBe(false);
  });

  it("is not different content that is no later", () => {
    expect(offered(snapshot("2026-12-18T07:00:00-05:00", EARLY, changed))).toBe(false);
    expect(offered(snapshot("2026-12-18T11:00:00Z", LATE, changed))).toBe(false);
  });
});

describe("a newer NFL file", () => {
  const held = parseNflFile(main, "main");
  const file = (time: string, players = held.players, timeKind: NflFile["timeKind"] = held.timeKind): NflFile => ({ ...held, time, timeKind, players });
  const later = "2026-12-19T00:00:00Z";
  const earlier = "2026-12-17T00:00:00Z";
  const fewer = held.players.slice(1);

  it("has a later time and different players, whatever the kind of time", () => {
    expect(isNewerNfl(file(later, fewer), held)).toBe(true);
    expect(isNewerNfl(file(later, fewer, "fetched_at"), held)).toBe(true);
    expect(isNewerNfl(file(later), held)).toBe(false);
    expect(isNewerNfl(file(later, held.players, "fetched_at"), held)).toBe(false);
    expect(isNewerNfl(file(held.time, fewer), held)).toBe(false);
    expect(isNewerNfl(file(earlier, fewer), held)).toBe(false);
  });

  it("is not a list saved again with the same numbers", () => {
    const [row] = held.players;
    const mini = (time: string, projection = 10): NflFile =>
      ({ ...held, source: "mini", time, players: [{ ...row, slate: "Early Slate", projection, updated_at: time }] });
    expect(isNewerNfl(mini(later), mini(held.time))).toBe(false);
    expect(isNewerNfl(mini(later, 11), mini(held.time))).toBe(true);
  });

  it("is judged per source, counting a source that had nothing uploaded", () => {
    const newer = newerNfl({ main: file(later), showdown: file(later) }, { main: held, showdown: null });
    expect(Object.keys(newer!.data)).toEqual(["showdown"]);
    expect(newerNfl({ showdown: file(later) }, { main: held })).toBeNull();
  });
});

describe("checking when the tab returns", () => {
  const returnToTab = (state: DocumentVisibilityState = "visible") => act(async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
    document.dispatchEvent(new Event("visibilitychange"));
  });
  // Only `Date` moves, as after a sleep that stopped `performance.now()`.
  beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(0); });
  afterEach(() => { vi.useRealTimers(); });
  const start = (fetchLatest: () => Promise<number | null>, initial: number | null = 1) => renderHook(
    ({ shown }) => useNewerData({ shown, fetchLatest, pick: (latest: number, held: number) => (latest > held ? { data: latest, versions: [String(latest)] } : null) }),
    { initialProps: { shown: initial } });

  it("offers what a check found, at most once a minute, and only when the tab is visible", async () => {
    const fetchLatest = vi.fn(async () => 2);
    const { result } = start(fetchLatest);

    await returnToTab("hidden");
    expect(fetchLatest).not.toHaveBeenCalled();
    await returnToTab();
    expect(result.current.offer).toBe(2);
    vi.setSystemTime(CHECK_INTERVAL_MS - 1);
    await returnToTab();
    expect(fetchLatest).toHaveBeenCalledTimes(1);
    vi.setSystemTime(CHECK_INTERVAL_MS);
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
    vi.setSystemTime(CHECK_INTERVAL_MS);
    await returnToTab();

    expect(result.current.offer).toBe(2);
  });

  it("hides a dismissed version until a newer one is published", async () => {
    let answer = 2;
    const { result } = start(async () => answer);
    await returnToTab();

    act(() => result.current.dismiss());
    vi.setSystemTime(CHECK_INTERVAL_MS);
    await returnToTab();
    expect(result.current.offer).toBeNull();

    answer = 3;
    vi.setSystemTime(2 * CHECK_INTERVAL_MS);
    await returnToTab();
    expect(result.current.offer).toBe(3);
  });

  it("checks what comes on screen only if the tab was away since it was last fetched or checked", async () => {
    const fetchLatest = vi.fn(async () => 2);
    const { result, rerender } = start(fetchLatest);
    const leaveAndShow = async () => { rerender({ shown: null }); await act(async () => rerender({ shown: 1 })); };

    await leaveAndShow();
    expect(fetchLatest).not.toHaveBeenCalled();

    rerender({ shown: null });
    await returnToTab();
    await act(async () => rerender({ shown: 1 }));
    expect(fetchLatest).toHaveBeenCalledTimes(1);
    vi.setSystemTime(CHECK_INTERVAL_MS);
    await leaveAndShow();
    expect(fetchLatest).toHaveBeenCalledTimes(1);

    rerender({ shown: null });
    await returnToTab();
    act(() => result.current.fetched());
    await act(async () => rerender({ shown: 1 }));
    expect(fetchLatest).toHaveBeenCalledTimes(1);
  });

  it("holds the switch to the same minute", async () => {
    const fetchLatest = vi.fn(async () => 2);
    const { rerender } = start(fetchLatest);
    await returnToTab();

    await returnToTab();
    rerender({ shown: null });
    vi.setSystemTime(CHECK_INTERVAL_MS - 1);
    await act(async () => rerender({ shown: 1 }));

    expect(fetchLatest).toHaveBeenCalledTimes(1);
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

describe("checking while something says newer data exists", () => {
  afterEach(() => { vi.useRealTimers(); });

  it("asks at once, then about once a minute whatever the device's clock does, until it no longer does", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval", "performance"] });
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    const fetchLatest = vi.fn(async () => null);
    const { rerender } = renderHook(({ recheck }) => useNewerData({ shown: 1, fetchLatest, pick: () => null, recheck }), { initialProps: { recheck: true } });
    const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

    expect(fetchLatest).toHaveBeenCalledTimes(1);
    await pass(CHECK_INTERVAL_MS);
    expect(fetchLatest).toHaveBeenCalledTimes(2);
    vi.setSystemTime(Date.now() - 3 * 60 * 60_000);
    await pass(CHECK_INTERVAL_MS);
    expect(fetchLatest).toHaveBeenCalledTimes(3);
    rerender({ recheck: false });
    await pass(5 * CHECK_INTERVAL_MS);
    expect(fetchLatest).toHaveBeenCalledTimes(3);
  });
});
