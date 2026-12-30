import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import golden from "../fixtures/etr-golden-snapshot.json";
import fixture from "../fixtures/synthetic-etr-status.json";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { click, resetPage, startApp, tab } from "./nba-test-helpers";
import { chooseSlate } from "./slate-menu-test-helpers";

const snapshot = { ...golden, source: { ...golden.source, updatedAt: "2026-12-29T21:12:00Z" } };
let routes: Record<string, unknown>;
let visibility: DocumentVisibilityState;
const asked: string[] = [];

beforeEach(() => {
  resetPage();
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval", "performance"] });
  vi.setSystemTime(Date.parse("2026-12-29T23:08:00Z"));
  visibility = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibility);
  vi.spyOn(console, "error").mockImplementation(() => {});
  routes = { "/api/snapshot": snapshot, "/api/etr-status": fixture, "/api/nfl/main": main, "/api/nfl/showdown": showdown };
  asked.length = 0;
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
async function start() {
  await startApp(snapshot);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    asked.push(url);
    if (routes[url] instanceof Promise) return routes[url] as Promise<Response>;
    return routes[url] === undefined ? new Response("", { status: 404 }) : routes[url] instanceof Response ? (routes[url] as Response).clone() : Response.json(routes[url]);
  }));
  // The first read went out before these routes were in place.
  await tick(60_000);
}
const tick = async (ms: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); await settle(); };
// The freshness line of the view on screen: role queries leave out hidden views.
const line = () => screen.getByRole("button", { name: /^(ETR|Changed|Fetched) / });
const state = () => line().getAttribute("data-state");
/** The timeline's marks in the Slate details that the line just opened and focused. */
function openedMarks() {
  const details = document.activeElement!.closest("details")!;
  expect(document.activeElement!.textContent).toContain("Slate details");
  expect(details.open).toBe(true);
  return [...details.querySelectorAll("[data-mark]")].map((row) => row.getAttribute("data-mark"));
}
const reads = () => asked.filter((url) => url === "/api/etr-status").length;
const show = async (next: DocumentVisibilityState) => {
  visibility = next;
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
  await settle();
};

describe("ETR freshness on the page", () => {
  it("shows the line, and ages it while the page stays open", async () => {
    await start();
    expect(line().textContent).toContain("ETR 1h ago");
    expect(line().textContent).toContain("checked 4m");
    expect(state()).toBe("ok");

    routes["/api/etr-status"] = new Response("", { status: 500 });
    await tick(45 * 60_000);

    expect(line().textContent).toContain("ETR 2h ago");
    expect(line().textContent).toContain("not checked for 49m");
    expect(state()).toBe("overdue");
  });

  it("reads the status once a minute while the tab is visible, and not while it is hidden", async () => {
    await start();
    const before = reads();
    await tick(60_000);
    expect(reads()).toBe(before + 1);

    await show("hidden");
    await tick(5 * 60_000);
    expect(reads()).toBe(before + 1);

    await show("visible");
    expect(reads()).toBe(before + 2);
  });

  it("does not turn amber on return until the first read back settles", async () => {
    await start();
    await show("hidden");
    const shown = line().textContent;
    await tick(60 * 60_000);
    expect(line().textContent).toBe(shown);

    let answer!: (response: Response) => void;
    routes["/api/etr-status"] = new Promise<Response>((resolve) => { answer = resolve; });
    await show("visible");
    expect(state()).toBe("ok");

    await act(async () => { answer(new Response("", { status: 500 })); });
    await settle();
    expect(state()).toBe("overdue");
  });

  it("keeps reading after the device's clock is stepped back", async () => {
    await start();
    const before = reads();
    vi.setSystemTime(Date.now() - 3 * 60 * 60_000);
    await tick(60_000);
    expect(reads()).toBe(before + 1);
  });

  it("reads again, without turning amber first, after a sleep that stopped performance.now()", async () => {
    await start();
    await show("hidden");
    const before = reads();
    vi.setSystemTime(Date.now() + 60 * 60_000);

    routes["/api/etr-status"] = new Promise<Response>(() => {});
    await show("visible");

    expect(reads()).toBe(before + 1);
    expect(state()).toBe("ok");
  });

  it("opens Slate details on the timeline from the line, from the Players tab too", async () => {
    await start();
    await tab("Players");

    // Found as a button, so Enter and Space work as a click does.
    await act(async () => { fireEvent.click(line()); });

    expect(openedMarks()).toEqual(["data", "ok", "next"]);
  });

  it("asks for the data when a check has seen a newer version, and offers it", async () => {
    await start();
    routes["/api/etr-status"] = { version: 1, sources: { nba: { ...fixture.sources.nba, updatedAt: "2026-12-29T23:00:00+00:00" } } };
    await tick(60_000);
    expect(line().textContent).toContain("newer version found");
    expect(screen.queryByRole("group", { name: "Newer data" })).toBeNull();

    routes["/api/snapshot"] = { ...snapshot, metric: "Newer metric", players: snapshot.players.map((player, index) => (index ? player : { ...player, minutes: 1 })), source: { ...snapshot.source, updatedAt: "2026-12-29T23:00:00Z" } };
    await tick(60_000);

    expect(within(screen.getByRole("group", { name: "Newer data" })).getByRole("button", { name: "Load" })).toBeDefined();
  });

  it("gives each NFL slate its own source's line", async () => {
    // The fixture's change time, moved onto the example file's.
    routes["/api/etr-status"] = { ...fixture, sources: { ...fixture.sources, showdown: { ...fixture.sources.showdown, changedAt: showdown.time } } };
    await start();
    await click("NFL");
    await settle();
    expect(line().textContent).toMatch(/ETR 11d ago.*checked \d+m/);
    expect(state()).toBe("ok");

    await chooseSlate("showdown:BUF@MIA");
    await settle();
    expect(line().textContent).toMatch(/Changed 11d ago.*checked \d+m/);
    expect(state()).toBe("ok");

    await act(async () => { fireEvent.click(line()); });
    expect(openedMarks()).toEqual(["data", "ok", "next"]);
  });
});
