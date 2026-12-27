import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { onPhone, onWide, SolvingWorker } from "./nba-test-helpers";
import { NflView } from "./NflView";
import { chooseSlate, slateMenu } from "./slate-menu-test-helpers";

let files: Record<string, () => Response | Promise<Response>>;
const uploaded = (body: unknown) => () => Response.json(body);
const missing = () => new Response("", { status: 404 });

beforeEach(() => {
  localStorage.clear();
  SolvingWorker.last = null;
  vi.stubEnv("DEV", false);
  onPhone();
  files = { "/api/nfl/main": uploaded(main), "/api/nfl/showdown": uploaded(showdown) };
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (files[url] ?? missing)()));
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

const show = async () => { render(<NflView />); await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
const click = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const tabs = () => screen.queryByRole("group", { name: "NFL view" });
const playersTab = () => act(async () => { fireEvent.click(within(tabs()!).getByRole("button", { name: "Players" })); });
const skeletonSlots = () => [...document.querySelectorAll(".lt.sk .lt-slot")].map((cell) => cell.textContent);
const message = (role: "status" | "alert", title: string) => screen.getByRole("heading", { name: title }).closest(`[role="${role}"]`)!.textContent;
const failWorker = () => act(async () => { SolvingWorker.last!.onerror!({ message: "" } as ErrorEvent); });

describe("NFL while its file is loading", () => {
  it("draws the rows to come with their slot names, after 300 ms", async () => {
    vi.useFakeTimers();
    files["/api/nfl/main"] = () => new Promise<Response>(() => {});
    render(<NflView />);
    expect(skeletonSlots()).toEqual([]);

    await act(async () => { await vi.advanceTimersByTimeAsync(300); });

    expect(skeletonSlots()).toEqual(["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST"]);
    expect(screen.getByText("Loading Main projections…").getAttribute("role")).toBe("status");
    expect(tabs()).not.toBeNull();
  });
});

describe("NFL without a file", () => {
  it("says nothing is uploaded, without tabs, and opens the slate menu", async () => {
    files["/api/nfl/main"] = missing;
    await show();

    expect(message("status", "No main slate yet")).toContain("ETR's projections haven't been uploaded. Another slate may be ready.");
    expect(tabs()).toBeNull();
    await click("Choose a slate");
    expect(slateMenu()).not.toBeNull();
  });

  it("says the projections couldn't be loaded, and loads them on Try again", async () => {
    files["/api/nfl/main"] = () => Promise.reject(new TypeError("Failed to fetch"));
    await show();
    expect(screen.getByRole("alert").textContent).toBe("Couldn't load the projectionsCheck your connection, then try again.");
    expect(tabs()).toBeNull();

    files["/api/nfl/main"] = uploaded(main);
    await click("Try again");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });

    expect(screen.queryByRole("alert")).toBeNull();
    expect(tabs()).not.toBeNull();
  });

  it("says a file it can't parse can't be read, without the parser's words", async () => {
    files["/api/nfl/main"] = uploaded({ ...main, source: "showdown" });
    await show();

    expect(screen.getByRole("alert").textContent).toBe("Couldn't load the projectionsThe published file can't be read.");
    expect(console.error).toHaveBeenCalledWith("NFL_LOAD_FAILED", expect.any(Object));
  });

  it("says a file without a list of players has none", async () => {
    files["/api/nfl/main"] = uploaded({ ...main, players: null });
    await show();

    expect(screen.getByRole("alert").textContent).toBe("Couldn't load the projectionsThis NFL file has no players.");
  });

  it("blames the server, not the connection, for a failed answer", async () => {
    files["/api/nfl/main"] = () => new Response("", { status: 503 });
    await show();

    expect(screen.getByRole("alert").textContent).toBe("Couldn't load the projectionsSomething went wrong on the server. Try again in a moment.");
  });

  it("says a file of another version can't be read", async () => {
    files["/api/nfl/main"] = uploaded({ ...main, version: 2 });
    await show();

    expect(screen.getByRole("alert").textContent).toContain("The published file is a version this page can't read. Expected version 1.");
  });
});

describe("NFL without a built-in lineup", () => {
  it("shows the lineup's shape while it is built", async () => {
    vi.useFakeTimers();
    render(<NflView />);
    // The file arrives, then the lineup is held back as long as a load is.
    await act(async () => { await vi.advanceTimersByTimeAsync(20); });
    await act(async () => { await vi.advanceTimersByTimeAsync(400); });

    expect(screen.getByText("Building the best lineup…").getAttribute("role")).toBe("status");
    expect(skeletonSlots()).toHaveLength(9);
  });

  it("says the optimizer stopped, with no salary panel, and tries again", async () => {
    await show();
    await failWorker();

    expect(message("status", "The lineup couldn't be built")).toBe("The lineup couldn't be builtThe optimizer stopped unexpectedly.");
    expect(screen.getByRole("button", { name: "Built-in" }).textContent).toBe("Built-innot built");
    expect(document.querySelector(".meta")).toBeNull();
    expect(screen.getByRole("button", { name: "Choose players" })).toBeDefined();

    await click("Try again");
    expect(screen.queryByRole("heading", { name: "The lineup couldn't be built" })).toBeNull();
  });

  it("says why a file's problem stops any lineup", async () => {
    files["/api/nfl/main"] = uploaded({ ...main, players: [...main.players, main.players[0]] });
    await show();

    expect(message("status", "A lineup can't be built")).toBe(`A lineup can't be built${main.players[0].player} is listed twice with the same position and team.`);
    expect(screen.getByRole("button", { name: "See players" })).toBeDefined();
    expect(screen.queryByRole("group", { name: "Lineup shown" })).toBeNull();
    expect(screen.getByText("Slate details")).toBeDefined();
  });

  it("shows the reason on the left of the players on a wide screen, with Slate details and no way elsewhere", async () => {
    onWide();
    files["/api/nfl/main"] = uploaded({ ...main, players: [...main.players, main.players[0]] });
    await show();

    expect(message("status", "A lineup can't be built")).toContain("listed twice with the same position and team.");
    expect(screen.getByText("Slate details")).toBeDefined();
    expect(screen.getByRole("table", { name: "Players" })).toBeDefined();
    expect(screen.queryByRole("button", { name: "See players" })).toBeNull();
  });

  it("says ETR sent no captain numbers for a game", async () => {
    files["/api/nfl/showdown"] = uploaded({ ...showdown, players: showdown.players.map((player) => ({ ...player, cpt_salary: null })) });
    await show();
    await chooseSlate("showdown:BRZ@APX");

    expect(message("status", "A lineup can't be built")).toBe("A lineup can't be builtETR sent no captain numbers for this game.");
  });
});

describe("the NFL Team filter", () => {
  const rows = () => [...document.querySelectorAll(".lt-row")];
  const team = () => screen.getByRole<HTMLSelectElement>("combobox", { name: "Team" });
  const choose = (value: string) => act(async () => { fireEvent.change(team(), { target: { value } }); });
  const [first] = main.players;
  const onTeam = main.players.filter((player) => player.team === first.team);

  it("narrows the players with the search and position, and clears with them", async () => {
    await show();
    await playersTab();
    expect([...team().options].map((option) => option.textContent)).toEqual(["Team", ...[...new Set(main.players.map((player) => player.team))].sort()]);

    await choose(first.team);
    expect(rows()).toHaveLength(onTeam.length);
    await click(first.position);
    expect(rows()).toHaveLength(onTeam.filter((player) => player.position === first.position).length);
    await act(async () => { fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzzz" } }); });
    expect(screen.getByText("Try another position or team.")).toBeDefined();
    await click("Clear search and filters");

    expect(team().value).toBe("All");
    expect(rows()).toHaveLength(main.players.length);
  });
});

describe("Showdown's reading key", () => {
  it("says what Lock and Captain do", async () => {
    await show();
    const note = "Lock keeps a player in any slot. Captain makes them your captain.";
    expect(screen.queryByText(note)).toBeNull();

    await chooseSlate("showdown:BRZ@APX");

    expect(screen.getByText(note)).toBeDefined();
  });
});
