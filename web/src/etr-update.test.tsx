import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import golden from "../fixtures/etr-golden-snapshot.json";
import fixture from "../fixtures/synthetic-etr-status.json";
import mini from "../fixtures/synthetic-nfl-mini.json";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { changeBar, click, projection, resetPage, startApp, tab, type } from "./nba-test-helpers";
import type { ShareCard } from "./share-card";
import { chooseSlate } from "./slate-menu-test-helpers";

const snapshot = { ...golden, source: { ...golden.source, updatedAt: "2026-12-29T21:12:00Z" } };
const LATER = "2026-12-29T23:00:00Z";
/** A route's body, or a promise of it for an answer that is slow to come. */
let routes: Record<string, unknown>;
let visibility: DocumentVisibilityState;

beforeEach(() => {
  resetPage();
  visibility = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibility);
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval", "performance"] });
  vi.setSystemTime(Date.parse("2026-12-29T23:08:00Z"));
  vi.spyOn(console, "error").mockImplementation(() => {});
  routes = { "/api/snapshot": snapshot, "/api/etr-status": fixture, "/api/nfl/main": main, "/api/nfl/mini": mini, "/api/nfl/showdown": showdown };
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const tick = async (ms: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); await settle(); };
async function start() {
  await startApp(snapshot);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (routes[url] === undefined ? new Response("", { status: 404 }) : Response.json(await routes[url]))));
  await tick(60_000);
}
const line = () => screen.getByRole("button", { name: /^(ETR|Changed|Fetched) / });
const checkSaw = (updatedAt: string) => ({ version: 1, sources: { nba: { ...fixture.sources.nba, updatedAt } } });

describe("an ETR update that changes no numbers", () => {
  it("is taken on quietly: the newer time, no notice", async () => {
    await start();
    routes["/api/etr-status"] = checkSaw(LATER);
    routes["/api/snapshot"] = { ...snapshot, source: { ...snapshot.source, updatedAt: LATER } };
    await tick(60_000);
    await tick(60_000);

    expect(line().getAttribute("data-state")).toBe("ok");
    expect(line().textContent).toContain("ETR 11m ago");
    expect(screen.queryByRole("group", { name: "Newer data" })).toBeNull();
  });
});

const changed = { ...snapshot, players: snapshot.players.map((player, index) => (index ? player : { ...player, minutes: 1 })), source: { ...snapshot.source, updatedAt: LATER } };
const state = () => line().getAttribute("data-state");
const nflSaw = (name: "main" | "mini" | "showdown", time: string) => ({ version: 1, sources: {
  [name]: { ...fixture.sources[name], [name === "showdown" ? "changedAt" : "updatedAt"]: time, overdueAt: "2026-12-30T06:00:00Z" },
} });
const see = async (next: DocumentVisibilityState) => {
  visibility = next;
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
};
const openDetails = () => act(async () => { line().click(); });
const [first] = snapshot.players;
const edit = async () => { await tab("Players"); await click(`Edit ${first!.name}`); await type(projection(first!.name), "70"); };

describe("a shared image", () => {
  const drawn: (string | undefined)[] = [];
  const share = vi.fn(async (_: { files: File[] }) => {});
  beforeEach(() => {
    drawn.length = 0;
    share.mockClear();
    vi.doMock("./card-image", () => ({ cardImage: async (_: string, { projections }: ShareCard) => { drawn.push(projections); return new File([projections ?? ""], "x.png"); } }));
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(pointer: coarse)", addEventListener: () => {}, removeEventListener: () => {} }));
    vi.stubGlobal("navigator", { ...navigator, canShare: () => true, share });
  });
  afterEach(() => { vi.doUnmock("./card-image"); });
  const drawing = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 300)); });
  const NEW = "Projections updated Dec 29, 6:00 PM ET";

  it("is drawn again when the same numbers are republished, but not for newer ones not loaded", async () => {
    await start();
    await drawing();
    routes["/api/etr-status"] = checkSaw(LATER);
    routes["/api/snapshot"] = { ...snapshot, source: { ...snapshot.source, updatedAt: LATER } };
    await tick(60_000);
    await tick(60_000);
    await drawing();
    expect(drawn).toEqual(["Projections updated Dec 29, 4:12 PM ET", NEW]);

    const newest = "2026-12-29T23:09:00Z";
    routes["/api/etr-status"] = checkSaw(newest);
    routes["/api/snapshot"] = { ...changed, source: { ...changed.source, updatedAt: newest } };
    await tick(60_000);
    await tick(60_000);
    await drawing();
    expect(state()).toBe("ready");
    await click("Share");

    expect(await share.mock.calls[0]![0].files[0]!.text()).toBe(NEW);
    expect(drawn).toHaveLength(2);
  });
});

describe("an ETR update on its way", () => {
  it("waits, then is ready, and loads from Slate details after the notice is dismissed", async () => {
    await start();
    routes["/api/etr-status"] = checkSaw(LATER);
    await tick(60_000);
    expect(state()).toBe("waiting");

    routes["/api/snapshot"] = changed;
    await tick(60_000);
    expect(state()).toBe("ready");
    await click("Dismiss newer lineup notice");
    expect(state()).toBe("ready");

    await openDetails();
    await click("Load the newer lineup");

    expect(state()).toBe("ok");
    expect(screen.queryByRole("button", { name: "Load the newer lineup" })).toBeNull();
    expect(screen.getAllByRole("status").map((status) => status.textContent)).toContain("Loaded the newer lineup.");
  });

  it("is delayed after 30 minutes unpublished, and not before", async () => {
    await start();
    routes["/api/etr-status"] = checkSaw(LATER);
    await tick(60_000);
    // The status stays fresh, so only the unpublished data is at fault.
    routes["/api/etr-status"] = { version: 1, sources: { nba: { ...fixture.sources.nba, updatedAt: LATER, overdueAt: "2026-12-30T06:00:00Z" } } };
    await tick(29 * 60_000);
    expect(state()).toBe("waiting");

    await tick(2 * 60_000);
    expect(state()).toBe("delayed");
  });

  it("is never promised for an imported snapshot", async () => {
    await start();
    const file = { text: async () => JSON.stringify(snapshot) };
    await act(async () => { fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } }); });
    routes["/api/etr-status"] = checkSaw(LATER);
    await tick(60_000);

    expect(state()).toBe("unknown");
  });

  it("keeps edits when the same numbers are published under a later time", async () => {
    await start();
    await edit();
    routes["/api/etr-status"] = checkSaw(LATER);
    routes["/api/snapshot"] = { ...snapshot, source: { ...snapshot.source, updatedAt: LATER } };
    await tick(60_000);
    await tick(60_000);

    expect(state()).toBe("ok");
    expect(changeBar()).toContain("1 change");
    expect(projection(first!.name).value).toBe("70");
  });

  it("takes on a republished NFL file the same way", async () => {
    await start();
    await click("NFL");
    await settle();
    const later = "2026-12-29T23:00:00+00:00";
    routes["/api/etr-status"] = { version: 1, sources: { main: { ...fixture.sources.main, updatedAt: later } } };
    routes["/api/nfl/main"] = { ...main, time: later };
    await tick(60_000);
    await tick(60_000);

    expect(state()).toBe("ok");
    expect(screen.queryByRole("group", { name: "Newer data" })).toBeNull();
  });

  it("is ready on the NFL slate the newer file has, and on no other", async () => {
    await start();
    await click("NFL");
    await settle();
    const later = "2026-12-29T23:00:00+00:00";
    routes["/api/etr-status"] = { version: 1, sources: { main: { ...fixture.sources.main, updatedAt: later }, showdown: { ...fixture.sources.showdown, changedAt: showdown.time } } };
    routes["/api/nfl/main"] = { ...main, time: later, players: main.players.slice(1) };
    await tick(60_000);
    await tick(60_000);
    expect(state()).toBe("ready");
    expect(within(screen.getByRole("group", { name: "Newer data" })).getByRole("button", { name: "Load" })).toBeDefined();

    await chooseSlate("showdown:BUF@MIA");
    await settle();

    expect(state()).toBe("ok");
  });

  it("is ready while a still newer version is coming, and on the way again once loaded", async () => {
    await start();
    routes["/api/etr-status"] = checkSaw(LATER);
    routes["/api/snapshot"] = changed;
    await tick(60_000);
    await tick(60_000);
    routes["/api/etr-status"] = checkSaw("2026-12-29T23:09:00Z");
    await tick(60_000);
    expect(state()).toBe("ready");

    await click("Dismiss newer lineup notice");
    await openDetails();
    await click("Load the newer lineup");

    expect(state()).toBe("waiting");
  });

  it.each([
    ["NBA", "/api/snapshot", changed, { version: 1, sources: { nba: { ...fixture.sources.nba, updatedAt: LATER, overdueAt: "2026-12-30T06:00:00Z" } } }],
    ["NFL", "/api/nfl/main", { ...main, time: LATER, players: main.players.slice(1) }, nflSaw("main", LATER)],
  ])("isn't called delayed before the %s data has been read again after a return", async (sport, route, published, status) => {
    await start();
    if (sport === "NFL") { await click("NFL"); await settle(); }
    routes["/api/etr-status"] = status;
    await tick(60_000);
    await see("hidden");
    await tick(31 * 60_000);

    // The status answers at once, the data doesn't.
    let answer!: (body: unknown) => void;
    routes[route] = new Promise((resolve) => { answer = resolve; });
    await see("visible");
    await settle();
    expect(state()).toBe("waiting");

    await act(async () => { answer(published); });
    await settle();
    expect(state()).toBe("ready");
  });

  it("leaves an imported snapshot's own time after a republished one was taken on", async () => {
    await start();
    routes["/api/etr-status"] = checkSaw(LATER);
    routes["/api/snapshot"] = { ...snapshot, source: { ...snapshot.source, updatedAt: LATER } };
    await tick(60_000);
    await tick(60_000);
    const file = { text: async () => JSON.stringify({ ...snapshot, source: { ...snapshot.source, updatedAt: "2026-12-29T20:00:00Z" } }) };
    await act(async () => { fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } }); });

    expect(line().textContent).toContain("ETR 3h ago");
  });
});

describe("a newer NFL file with nothing for the slate on screen", () => {
  const without = <File extends { players: { slate?: string }[] }>(file: File, slate: string) =>
    ({ ...file, time: LATER, players: file.players.filter((row) => row.slate !== slate) });
  const another = <File extends { players: { slate?: string; salary?: number | null }[] }>(file: File, slate: string) =>
    ({ ...file, time: LATER, players: file.players.map((row) => (row.slate === slate ? row : { ...row, salary: (row.salary ?? 0) + 100 })) });

  it.each([
    ["showdown", "showdown:BUF@MIA", "no longer has it", without(showdown, "BUF@MIA")],
    ["showdown", "showdown:BUF@MIA", "changes only another", another(showdown, "BUF@MIA")],
    ["mini", "mini:Afternoon Slate", "no longer has it", without(mini, "Afternoon Slate")],
    ["mini", "mini:Afternoon Slate", "changes only another", another(mini, "Afternoon Slate")],
  ] as const)("promises nothing on a %s slate %s when the file %s", async (source, key, _case, published) => {
    await start();
    await click("NFL");
    await settle();
    await chooseSlate(key);
    routes["/api/etr-status"] = nflSaw(source, LATER);
    routes[`/api/nfl/${source}`] = published;
    await tick(60_000);
    await tick(31 * 60_000);

    expect(screen.getByRole("group", { name: "Newer data" })).toBeDefined();
    expect(state()).toBe("ok");
  });

  it("offers a Mini slate's own list at that list's time", async () => {
    await start();
    await click("NFL");
    await settle();
    await chooseSlate("mini:Afternoon Slate");
    routes["/api/etr-status"] = nflSaw("mini", LATER);
    routes["/api/nfl/mini"] = { ...mini, time: LATER, players: mini.players.map((row) => ({ ...row, salary: row.salary + 100, updated_at: "2026-12-29T22:00:00+00:00" })) };
    await tick(60_000);
    await tick(60_000);
    expect(state()).toBe("ready");

    await openDetails();
    await settle();

    expect(screen.getByRole("button", { name: "Load the newer projections" }).closest("li")!.textContent).toContain("5:00 PM ET");
  });
});
