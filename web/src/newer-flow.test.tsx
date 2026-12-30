import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { chosenSlate, slateButton } from "./slate-menu-test-helpers";
import example from "../fixtures/synthetic-example-snapshot.json";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { changeBar, click, onWide, pressed, projection, resetPage, SolvingWorker, startApp, tab, type } from "./nba-test-helpers";

const published = { ...example, snapshotId: "published-slate" };
const [first, ...others] = published.players;
const newer = { ...published, metric: "Newer metric", players: [{ ...first, minutes: first.minutes + 1 }, ...others], source: { ...published.source, updatedAt: "2030-01-01T00:00:00Z" } };
const older = { ...newer, source: { ...published.source, updatedAt: "1990-01-01T00:00:00Z" } };
const newerMain = { ...main, time: "2030-01-01T00:00:00+00:00", players: main.players.filter((player) => player.position !== "QB") };
const newerShowdown = { ...showdown, time: "2030-01-01T00:00:00+00:00", players: showdown.players.slice(1) };

/** What each route answers now; a test changes it, then returns to the tab. */
let routes: Record<string, unknown>;
let clock: number;

beforeEach(() => {
  resetPage();
  clock = Date.parse("2026-12-18T02:00:00Z");
  vi.spyOn(Date, "now").mockImplementation(() => clock);
  vi.spyOn(console, "error").mockImplementation(() => {});
  routes = { "/api/snapshot": published, "/api/nfl/main": main, "/api/nfl/showdown": showdown };
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const fetchMock = vi.fn(async (url: string) => {
  const body = routes[url];
  return body === undefined ? new Response("", { status: 404 }) : body instanceof Response ? body.clone() : Response.json(body);
});

async function start() {
  await startApp(routes["/api/snapshot"]);
  // The status is read on its own schedule; what these tests count is the data.
  vi.stubGlobal("fetch", async (url: string) => (url === "/api/etr-status" ? new Response("", { status: 404 }) : fetchMock(url)));
  fetchMock.mockClear();
}
async function returnToTab() {
  clock += 61_000;
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
  await settle();
}
const nflTab = (name: string) => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name })); });
const openNfl = async () => { await click("NFL"); await settle(); await nflTab("Players"); fetchMock.mockClear(); };
const slate = () => chosenSlate();
const notice = () => screen.queryByRole("group", { name: "Newer data" })?.textContent ?? "";
const announced = (text: string) => screen.getAllByRole("status").some((status) => status.textContent === text);
const importFile = async (value: unknown) => {
  const file = { text: async () => JSON.stringify(value) };
  await act(async () => { fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } }); });
};
const WARNING = "Your changes won't carry over";
const SHOWDOWN_ONLY = "Showdown only";
const editJokic = async () => { await tab("Players"); await click("Edit Nikola Jokic"); await type(projection("Nikola Jokic"), "70"); };

describe("newer NBA data", () => {
  it("is offered, announced and left unfocused, and shown only on Load without another fetch", async () => {
    await start();
    routes["/api/snapshot"] = newer;
    const focused = document.activeElement;
    await returnToTab();

    expect(notice()).toContain("Newer lineup");
    expect(notice()).not.toContain(WARNING);
    expect(announced("Newer lineup available")).toBe(true);
    expect(document.activeElement).toBe(focused);
    expect(screen.queryByText("Newer metric")).toBeNull();

    document.documentElement.scrollTop = 500;
    await click("Load");

    expect(screen.getByText("Newer metric")).toBeDefined();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(notice()).toBe("");
    expect(announced("Loaded the newer lineup.")).toBe(true);
    expect(document.documentElement.scrollTop).toBe(0);
    expect(document.activeElement).toBe(within(screen.getByRole("group", { name: "NBA view" })).getByRole("button", { name: "Lineup" }));
  });

  it.each([["the same data", published], ["older data", older], ["a failed check", new Response("Forbidden", { status: 403 })], ["an Access login page", new Response("<html>Sign in</html>")]])(
    "shows nothing for %s", async (_case, answer) => {
      await start();
      routes["/api/snapshot"] = answer;
      await returnToTab();

      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(notice()).toBe("");
      expect(screen.queryByRole("alert")).toBeNull();
    });

  it("stays away when the same data is published again under a later time", async () => {
    await start();
    routes["/api/snapshot"] = newer;
    await returnToTab();
    await click("Dismiss newer lineup notice");

    routes["/api/snapshot"] = { ...newer, capturedAt: "2031-01-01T00:00:00Z" };
    await returnToTab();

    expect(notice()).toBe("");
  });

  it("warns that changes won't carry over, keeps them until Load, then opens on Built-in without them", async () => {
    await start();
    await editJokic();
    routes["/api/snapshot"] = newer;
    await returnToTab();

    expect(notice()).toContain(WARNING);
    expect(projection("Nikola Jokic").value).toBe("70");
    expect(changeBar()).toContain("1 change");

    await click("Load");

    expect(changeBar()).toBe("");
    expect(pressed("NBA view")).toBe("Players");
    await tab("Lineup");
    expect(pressed("Lineup shown")).toBe("Built-in");
  });

  it("warns about a Mine lineup even with every change undone", async () => {
    await start();
    await editJokic();
    await click("Optimize");
    SolvingWorker.last!.finish();
    await tab("Players");
    await click("Edit Nikola Jokic");
    await click("Undo changes");
    routes["/api/snapshot"] = newer;
    await returnToTab();

    expect(notice()).toContain(WARNING);
  });

  it("leaves a running solve alone until Load", async () => {
    await start();
    await editJokic();
    await click("Optimize");
    routes["/api/snapshot"] = newer;
    await returnToTab();

    expect(SolvingWorker.last!.terminated).toBe(false);
    expect(changeBar()).toContain("Optimizing…");

    await click("Load");

    expect(SolvingWorker.last!.terminated).toBe(true);
    expect(changeBar()).toBe("");
  });

  it("stays away once dismissed", async () => {
    await start();
    routes["/api/snapshot"] = newer;
    await returnToTab();

    await click("Dismiss newer lineup notice");
    await returnToTab();

    expect(notice()).toBe("");
    expect(screen.queryByText("Newer metric")).toBeNull();
  });

  it("is not looked for while an imported snapshot is on screen", async () => {
    await start();
    await importFile(older);
    routes["/api/snapshot"] = newer;
    await returnToTab();

    expect(fetchMock).not.toHaveBeenCalled();
    expect(notice()).toBe("");
  });

  it("is withdrawn when the user clears the snapshot", async () => {
    await start();
    routes["/api/snapshot"] = newer;
    await returnToTab();
    await click("Clear imported snapshot");

    expect(notice()).toBe("");
  });

  it("is not looked for while the example is on screen", async () => {
    delete routes["/api/snapshot"];
    await start();
    routes["/api/snapshot"] = newer;
    await returnToTab();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not offer itself on NFL when the check ends after the switch", async () => {
    await start();
    let answer!: (response: Response) => void;
    fetchMock.mockImplementationOnce(() => new Promise<Response>((done) => { answer = done; }));
    await returnToTab();

    await openNfl();
    await act(async () => { answer(Response.json(newer)); });
    await settle();

    expect(notice()).toBe("");
  });
});

describe("newer NFL data", () => {
  it("is offered and shown on Load, keeping the slate and the filters that still apply", async () => {
    await start();
    await openNfl();
    await click("QB");
    await type(screen.getByRole("searchbox", { name: "Search NFL players" }), "e");
    routes["/api/nfl/main"] = newerMain;
    await returnToTab();

    expect(notice()).toContain("Newer projections");
    expect(notice()).not.toContain(WARNING);
    expect(notice()).not.toContain(SHOWDOWN_ONLY);
    expect(screen.getByText("Sample Quarterback")).toBeDefined();

    await click("Load");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown"]);
    expect(notice()).toBe("");
    expect(announced("Loaded the newer projections.")).toBe(true);
    expect(screen.queryByText("Sample Quarterback")).toBeNull();
    // QB is gone from the file, so every position shows; the search stays.
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole<HTMLInputElement>("searchbox", { name: "Search NFL players" }).value).toBe("e");
    expect(slate()).toBe("main");
    expect(document.activeElement).toBe(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name: "Players" }));
  });

  it("sends focus to the slate button, not to NBA's hidden tabs, when the newer file allows no lineup", async () => {
    onWide();
    await start();
    await click("NFL");
    await settle();
    // A player listed twice: the slate has players but no lineup, so no Built-in and Mine tabs.
    routes["/api/nfl/main"] = { ...main, time: "2030-01-01T00:00:00+00:00", players: [...main.players, main.players[0]] };
    await returnToTab();

    await click("Load");

    expect(screen.getByRole("heading", { name: "A lineup can't be built" })).toBeDefined();
    expect(document.activeElement).toBe(slateButton());
  });

  it("says when only the other source is newer, and keeps the chosen one on Load", async () => {
    await start();
    await openNfl();
    routes["/api/nfl/showdown"] = newerShowdown;
    await returnToTab();

    expect(notice()).toContain(SHOWDOWN_ONLY);
    expect(notice()).not.toContain(WARNING);
    await click("Load");

    expect(slate()).toBe("main");
    expect(notice()).toBe("");
  });

  it("shows nothing for a failed check, and checks only the sport on screen", async () => {
    await start();
    await openNfl();
    routes["/api/nfl/main"] = routes["/api/nfl/showdown"] = new Response("Forbidden", { status: 403 });
    await returnToTab();

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown"]);
    expect(notice()).toBe("");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Sample Quarterback")).toBeDefined();
  });
});

describe("switching sports", () => {
  const asked = () => fetchMock.mock.calls.map(([url]) => url);
  const switchTo = async (sport: "NBA" | "NFL") => { await click(sport); await settle(); };

  // StrictMode, on in tests as on the dev server, runs NFL's first load twice.
  const FIRST_LOOK = ["/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown", "/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown"];

  it("asks for nothing more on a first look at NFL, even after the tab was away, or on a switch with it never away", async () => {
    await start();
    await returnToTab();
    fetchMock.mockClear();
    await switchTo("NFL");
    expect(asked()).toEqual(FIRST_LOOK);
    fetchMock.mockClear();
    clock += 61_000;

    await switchTo("NBA");
    await switchTo("NFL");

    expect(asked()).toEqual([]);
  });

  it("checks NFL when it comes on screen after a return on NBA", async () => {
    await start();
    await openNfl();
    await switchTo("NBA");
    routes["/api/nfl/main"] = newerMain;
    await returnToTab();
    expect(asked()).toEqual(["/api/snapshot"]);

    await switchTo("NFL");

    expect(asked()).toEqual(["/api/snapshot", "/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown"]);
    expect(notice()).toContain("Newer projections");
    expect(notice()).not.toContain(WARNING);
    expect(notice()).not.toContain(SHOWDOWN_ONLY);
  });

  it("checks NBA when it comes on screen after a return on NFL", async () => {
    await start();
    await openNfl();
    routes["/api/snapshot"] = newer;
    await returnToTab();
    expect(asked()).toEqual(["/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown"]);

    await switchTo("NBA");

    expect(asked()).toEqual(["/api/nfl/main", "/api/nfl/mini", "/api/nfl/showdown", "/api/snapshot"]);
    expect(notice()).toContain("Newer lineup");
  });
});
