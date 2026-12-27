import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import main from "../fixtures/synthetic-nfl-main.json";
import { click, lineupNames, resetPage, startApp, tab, type } from "./nba-test-helpers";
import { NflView } from "./NflView";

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
    expect(screen.getByText(/Chart of projection against salary/)).toBeDefined();

    await tab("Players");
    await click(`Edit ${other.name}`);
    await click("Exclude");

    expect(dot(other.id).getAttribute("data-state")).toBe("excluded");
  });

  it("names the player touched, and Edit opens their row in the lineup", async () => {
    await startApp();

    await touch(id(lineupPlayer));

    expect(tip().textContent).toMatch(/^Austin Reaves\$\d+\.\dK\d+\.\d pts, [+−]\d+\.\dEdit$/);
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
