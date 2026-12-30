import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import golden from "../fixtures/etr-golden-snapshot.json";
import fixture from "../fixtures/synthetic-etr-status.json";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { changeBar, click, projection, resetPage, startApp, tab, type } from "./nba-test-helpers";
import { chooseSlate } from "./slate-menu-test-helpers";

const snapshot = { ...golden, source: { ...golden.source, updatedAt: "2026-12-29T21:12:00Z" } };
const LATER = "2026-12-29T23:00:00Z";
let routes: Record<string, unknown>;

beforeEach(() => {
  resetPage();
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval", "performance"] });
  vi.setSystemTime(Date.parse("2026-12-29T23:08:00Z"));
  vi.spyOn(console, "error").mockImplementation(() => {});
  routes = { "/api/snapshot": snapshot, "/api/etr-status": fixture, "/api/nfl/main": main, "/api/nfl/showdown": showdown };
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const tick = async (ms: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); await settle(); };
async function start() {
  await startApp(snapshot);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (routes[url] === undefined ? new Response("", { status: 404 }) : Response.json(routes[url]))));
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
const openDetails = () => act(async () => { line().click(); });
const [first] = snapshot.players;
const edit = async () => { await tab("Players"); await click(`Edit ${first!.name}`); await type(projection(first!.name), "70"); };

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
});
