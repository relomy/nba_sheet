import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import golden from "../fixtures/etr-golden-snapshot.json";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { FakeWorker } from "./fake-worker";
import { chooseSlate, chosenSlate, openSlates, slateButton, slateMenu, slateRows } from "./slate-menu-test-helpers";

/** A snapshot updated 12 minutes before the fixed time below, with its first tip at 7 PM ET that day. */
const snapshot = {
  ...golden,
  source: { ...golden.source, updatedAt: "2026-12-26T21:48:00+00:00" },
  players: golden.players.map((player, index) => ({ ...player, tipoff: index ? "2026-12-27T01:00:00+00:00" : "2026-12-27T00:00:00+00:00" })),
};
const kicking = (file: { players: object[] }, kickoff: string) => ({ ...file, players: file.players.map((row) => ({ ...row, kickoff })) });
let routes: Record<string, () => Response>;

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(Date.parse("2026-12-26T22:00:00Z"));
  vi.stubGlobal("Worker", FakeWorker);
  routes = {
    "/api/snapshot": () => Response.json(snapshot),
    "/api/nfl/main": () => Response.json(kicking(main, "2026-12-27T18:00:00+00:00")),
    "/api/nfl/showdown": () => Response.json(kicking(showdown, "2026-12-27T01:00:00+00:00")),
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => routes[url]?.() ?? new Response("", { status: 404 })));
  document.head.innerHTML = '<meta name="theme-color" content="">';
  document.body.innerHTML = '<div id="root"></div>';
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const start = async () => { await act(async () => { await import("./main"); }); await settle(); };
const click = async (name: string | RegExp) => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })); }); await settle(); };
const sport = (name: string) => within(screen.getByRole("heading", { level: 1 })).getByRole("button", { name });
/** The header's text: the sport switch, the tabs and the line about the slate and its data. */
const header = () => screen.getByRole("banner").textContent;
/** The red, green and blue of a "#rrggbb" colour added up: less is darker. */
const brightness = (colour: string) => [1, 3, 5].reduce((sum, at) => sum + parseInt(colour.slice(at, at + 2), 16), 0);

describe("the page heading", () => {
  it("is NBA NFL, switches sport, says which is on and names the tab after it", async () => {
    await start();
    expect(screen.getAllByRole("heading", { level: 1 }).map((heading) => heading.textContent)).toEqual(["NBANFL"]);
    expect(sport("NBA").getAttribute("aria-pressed")).toBe("true");
    expect(document.title).toBe("NBA lineup");
    expect(screen.queryByRole("link")).toBeNull();

    await click("NFL");

    expect(sport("NFL").getAttribute("aria-pressed")).toBe("true");
    expect(sport("NBA").getAttribute("aria-pressed")).toBe("false");
    expect(document.title).toBe("NFL lineup");
  });

  it("has the slate, start time and data age on the line below", async () => {
    await start();
    expect(header()).toMatch(/Classic.*Tips 7:00 PM.*ETR 12m ago/);

    await click("NFL");

    expect(header()).toMatch(/Main slate.*Sun 1:00 PM.*ETR \d+d ago/);
  });

  it("switches the theme, keeps the choice and colours the browser's bar to match", async () => {
    localStorage.setItem("baseline-theme", "dark");
    await start();
    const bar = () => document.querySelector('meta[name="theme-color"]')!.getAttribute("content");
    const dark = bar()!;

    await click("Light mode");

    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("baseline-theme")).toBe("light");
    const light = bar()!;
    expect(brightness(dark)).toBeLessThan(brightness(light));

    await click("Switch to dark theme");
    expect(bar()).toBe(dark);
    expect(screen.getByRole("button", { name: "Switch to light theme" })).toBeDefined();
  });
});

describe("the NFL slate menu", () => {
  const openNfl = async () => { await start(); await click("NFL"); };

  it("lists each slate with its start, marking the chosen one, and names today and tonight", async () => {
    await openNfl();
    expect(slateRows("Classic")[0]).toBe("Main slate · Sun 1:00 PM");
    expect(slateRows("Showdown")[0]).toMatch(/ · Today 8:00 PM$/);
    expect(within(openSlates()).getByRole("button", { name: /^Main slate/ }).getAttribute("aria-pressed")).toBe("true");

    await chooseSlate("showdown:BUF@MIA");

    expect(chosenSlate()).toBe("showdown:BUF@MIA");
    expect(slateButton().textContent).toBe("BUF / MIA");
    expect(header()).toMatch(/BUF \/ MIA.*Tonight 8:00 PM/);
  });

  it("takes focus when it opens and gives it back on Escape and on a choice", async () => {
    await openNfl();
    slateButton().focus();
    fireEvent.click(slateButton());
    expect(slateMenu()!.contains(document.activeElement)).toBe(true);

    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(slateMenu()).toBeNull();
    expect(document.activeElement).toBe(slateButton());

    fireEvent.click(slateButton());
    await chooseSlate("main");
    expect(slateMenu()).toBeNull();
    expect(document.activeElement).toBe(slateButton());
  });

  it("takes focus on the chosen slate, not on the first", async () => {
    await openNfl();
    await chooseSlate("showdown:BUF@MIA");

    fireEvent.click(slateButton());

    expect(document.activeElement!.getAttribute("data-slate")).toBe("showdown:BUF@MIA");
  });

  it("keeps Tab inside itself and leaves the page's shortcuts alone", async () => {
    await openNfl();
    const menu = openSlates();
    const buttons = within(menu).getAllByRole("button");

    buttons.at(-1)!.focus();
    fireEvent.keyDown(buttons.at(-1)!, { key: "Tab" });
    expect(document.activeElement).toBe(buttons[0]);
    fireEvent.keyDown(buttons[0]!, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(buttons.at(-1));

    fireEvent.keyDown(buttons[0]!, { key: "/" });
    expect(screen.queryByRole("searchbox")).toBeNull();
  });

  it("says when the games did not load, and loads them on Retry", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const games = routes["/api/nfl/showdown"]!;
    routes["/api/nfl/showdown"] = () => new Response("", { status: 500 });
    await openNfl();
    expect(within(openSlates()).getByText("Couldn't load the other games")).toBeDefined();

    routes["/api/nfl/showdown"] = games;
    await click("Retry");

    expect(slateMenu()!.contains(document.activeElement)).toBe(true);
    expect(slateRows("Showdown")).toHaveLength(2);
  });
});
