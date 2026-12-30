import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import main from "../fixtures/synthetic-nfl-main.json";
import { click, lineupNames, resetPage, startApp, tab, type } from "./nba-test-helpers";
import { NflView } from "./NflView";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { chooseSlate } from "./slate-menu-test-helpers";

beforeEach(resetPage);
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const chart = () => document.querySelector<HTMLElement>(".price-chart");
const id = (name: string) => example.players.find((player) => player.name === name)!.id;
const dot = (playerId: string) => chart()!.querySelector(`[data-dot="${playerId}"]`)!;
/** Touches the chart where the player's dot is; jsdom puts the chart's corner at 0, 0. */
const touch = (playerId: string) => act(async () => {
  const at = { clientX: Number(dot(playerId).getAttribute("cx")), clientY: Number(dot(playerId).getAttribute("cy")), bubbles: true };
  fireEvent(chart()!.querySelector("svg")!, new MouseEvent("pointerdown", at));
});
const tip = () => chart()!.querySelector(".pc-tip")!;
const edit = () => act(async () => { fireEvent.click(within(tip() as HTMLElement).getByText("Edit")); });
const panel = (name: string) => screen.queryByRole("group", { name: `Edit ${name}` });
const lineupPlayer = "Austin Reaves";
const benched = () => example.players.find((player) => !lineupNames("Built-in").includes(player.name))!;

describe("the price chart on the page", () => {
  it("draws every player, marks the lineup's and the excluded, and hides itself from assistive technology", async () => {
    await startApp();
    const other = benched();

    expect(chart()!.querySelectorAll("[data-dot]")).toHaveLength(example.players.length);
    expect(dot(id(lineupPlayer)).getAttribute("data-state")).toBe("lineup");
    expect(dot(other.id).getAttribute("data-state")).toBe("other");
    expect(chart()!.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByText(/chart of .* player rows/i)).toBeDefined();

    await tab("Players");
    await click(`Edit ${other.name}`);
    await click("Exclude");

    expect(dot(other.id).getAttribute("data-state")).toBe("excluded");
  });

  it("marks no one while Mine is on screen and not built", async () => {
    await startApp();

    await click("Mine");

    expect(chart()!.querySelectorAll('[data-state="lineup"]')).toHaveLength(0);
  });

  it("names the player touched, and Edit opens their row in the lineup", async () => {
    await startApp();

    await touch(id(lineupPlayer));

    expect(within(tip() as HTMLElement).getByText(lineupPlayer)).toBeDefined();
    expect(within(tip() as HTMLElement).getByText(/^\$\d+\.\dK$/)).toBeDefined();
    expect(tip().textContent).toMatch(/\d+\.\d pts, [+−]\d+\.\d/);
    await edit();
    expect(panel(lineupPlayer)).not.toBeNull();
    expect(screen.getByRole("table", { name: "Built-in lineup" })).toBeDefined();
  });

  it("goes to Players for a player outside the lineup", async () => {
    await startApp();
    const other = benched();

    await touch(other.id);
    await edit();

    expect(screen.getByRole("table", { name: "Players" })).toBeDefined();
    expect(panel(other.name)).not.toBeNull();
  });

  it("dims the players outside the search on Players, and clears the search to open one of them", async () => {
    await startApp();
    await tab("Players");

    await type(screen.getByRole("searchbox", { name: "Search players" }), lineupPlayer);

    const outside = example.players.filter((player) => player.name !== lineupPlayer);
    expect(chart()!.querySelectorAll("[data-dim]")).toHaveLength(outside.length);

    // A touch prefers the players the filters leave, wherever it lands.
    await touch(outside[0].id);
    expect(tip().querySelector("b")!.textContent).toBe(lineupPlayer);

    await type(screen.getByRole("searchbox", { name: "Search players" }), "nobody at all");
    await touch(outside[0].id);
    const named = tip().querySelector("b")!.textContent!;
    await edit();

    expect(screen.getByRole<HTMLInputElement>("searchbox", { name: "Search players" }).value).toBe("");
    expect(panel(named)).not.toBeNull();
  });

  it("draws an NFL slate's players and opens one that was touched", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url === "/api/nfl/main" ? Response.json(main) : new Response("", { status: 404 }))));
    render(<NflView />);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 100)); });

    const dots = chart()!.querySelectorAll("[data-dot]");
    expect(dots.length).toBeGreaterThan(40);

    await touch(dots[0].getAttribute("data-dot")!);
    const named = tip().querySelector("b")!.textContent!;
    await edit();

    expect(panel(named)).not.toBeNull();
  });
});

/** The example's pool with `count` more players at one salary and projection. */
const extra = (count: number, name: string, salary: number, projection: number) => Array.from({ length: count }, (_, i) =>
  ({ ...example.players[0], id: `${name}${i}`, name: `${name} ${i}`, salary, projection, locked: false, excluded: false }));
const withPlayers = (players: unknown[]) => ({ ...example, players: [...example.players, ...players] });
const leftOutLine = () => screen.queryByText("Players with very low projections aren't on the chart");

describe("a large pool on the chart", () => {
  it("leaves out players with very low projections, and says so only then", async () => {
    await startApp(withPlayers(extra(20, "Scrub", 3000, 0.5)));

    expect(chart()!.querySelectorAll("[data-dot]")).toHaveLength(example.players.length);
    expect(leftOutLine()).not.toBeNull();

    cleanup();
    resetPage();
    await startApp();
    expect(leftOutLine()).toBeNull();
  });

  it("shrinks and fades the unlit dots above 120, not at 120, leaving the lineup's", async () => {
    const look = (playerId: string) => ["r", "opacity"].map((name) => Number(dot(playerId).getAttribute(name)));
    await startApp(withPlayers(extra(120 - example.players.length, "Regular", 5000, 25)));
    expect(chart()!.querySelectorAll("[data-dot]")).toHaveLength(120);
    const [usualSize, usualOpacity] = look("Regular0");
    const lit = look(id(lineupPlayer));
    expect(lit[0]).toBeGreaterThan(usualSize);

    cleanup();
    resetPage();
    await startApp(withPlayers(extra(121 - example.players.length, "Regular", 5000, 25)));

    const [size, opacity] = look("Regular0");
    expect(size).toBeLessThan(usualSize);
    expect(opacity).toBeLessThan(usualOpacity);
    expect(look(id(lineupPlayer))).toEqual(lit);
  });
});

describe("an NFL slate no lineup can be built from", () => {
  it("names a player on the chart but offers no Edit", async () => {
    const twice = showdown.players.find((player) => player.slate === "BRZ@APX")!;
    const file = { ...showdown, players: [...showdown.players, twice] };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url === "/api/nfl/showdown" ? Response.json(file) : new Response("", { status: 404 }))));
    render(<NflView />);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 100)); });
    await chooseSlate("showdown:BRZ@APX");

    await touch(chart()!.querySelector("[data-dot]")!.getAttribute("data-dot")!);

    expect(tip().querySelector("b")!.textContent).toBeTruthy();
    expect(within(tip() as HTMLElement).queryByText("Edit")).toBeNull();
  });
});
