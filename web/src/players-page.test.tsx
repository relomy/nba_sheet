import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import main from "../fixtures/synthetic-nfl-main.json";
import example from "../fixtures/synthetic-example-snapshot.json";
import { click, onPhone, playerNames, projection, resetPage, SolvingWorker, startApp, tab, type } from "./nba-test-helpers";
import { NflView } from "./NflView";
import { chooseSlate } from "./slate-menu-test-helpers";

beforeEach(() => { resetPage(); vi.spyOn(console, "error").mockImplementation(() => {}); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const table = () => screen.getByRole("table", { name: "Players" });
const headings = () => within(table()).getAllByRole("columnheader").map((header) => header.textContent);
const rowOf = (name: string) => within(table()).getByRole("button", { name: `Edit ${name}` }).closest("tr")!;
const panel = (name: string) => screen.getByRole("group", { name: `Edit ${name}` });

/** The fixture's first Showdown player, with captain numbers that are not one and a half times the others. */
const CAPTAIN = showdown.players[0];
const ownCaptainNumbers = { ...showdown, players: showdown.players.map((player) => (player === CAPTAIN ? { ...player, cpt_salary: 14000, cpt_projection: 30.1 } : player)) };

/** Six cheap players, three a side: every Showdown lineup from them has the same six. */
const SIX = { ...showdown, players: ["BRZ", "APX"].flatMap((team) => showdown.players.filter((player) => player.slate === "BRZ@APX" && player.team === team)
  .sort((a, b) => a.salary - b.salary).slice(0, 3)) };

const openNfl = async (slate?: string, showdownFile: unknown = ownCaptainNumbers, mainFile: unknown = main) => {
  localStorage.setItem("nfl-open-tab", "players");
  const files: Record<string, unknown> = { "/api/nfl/main": mainFile, "/api/nfl/showdown": showdownFile };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (url in files ? Response.json(files[url]) : new Response("", { status: 404 }))));
  render(<NflView />);
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
  if (slate) await chooseSlate(slate);
};

describe("the phone's players page", () => {
  beforeEach(onPhone);

  it("heads its rows with how many there are", async () => {
    await startApp();
    await tab("Players");
    expect(headings()).toEqual(["Pos", "28 players", "Salary/$1K", "Own", "Proj ↓min"]);

    await type(screen.getByRole("searchbox", { name: "Search players" }), "jokic");

    expect(headings()[1]).toBe("1 player");
  });

  it("says when nobody matches, and clears the search and filters", async () => {
    await startApp();
    await tab("Players");
    await type(screen.getByRole("searchbox", { name: "Search players" }), "zzz");

    expect(screen.getByRole("heading", { name: "No players match" })).toBeDefined();
    expect(screen.getByText("Try another position or team.")).toBeDefined();
    await click("Clear search and filters");
    expect(playerNames()).toHaveLength(28);
  });

  it("sorts by how far each projection is above what the salary usually buys", async () => {
    await startApp();
    await tab("Players");
    await click("Edit Brook Lopez");
    await type(projection("Brook Lopez"), "99");

    await type(screen.getByRole("combobox", { name: "Sort" }), "above");

    expect(playerNames()[0]).toBe("Brook Lopez");
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Sort" }).selectedOptions[0].textContent).toBe("Above price");
  });

  it("offers no sort by price when there is no chart to compare against", async () => {
    // One salary for everyone gives the chart no line to draw.
    await startApp({ ...example, players: example.players.map((player) => ({ ...player, salary: 5000 })), recommendation: { ...example.recommendation, salary: 40000 } });
    await tab("Players");
    const offered = [...screen.getByRole<HTMLSelectElement>("combobox", { name: "Sort" }).options].map((option) => option.textContent);

    expect(document.querySelector(".price-chart")).toBeNull();
    expect(offered).toContain("Projection");
    expect(offered).not.toContain("Above price");
  });

  it("offers no NFL sort by price when there is no chart either", async () => {
    await openNfl(undefined, showdown, { ...main, players: main.players.map((player) => ({ ...player, salary: 5000 })) });
    const offered = [...screen.getByRole<HTMLSelectElement>("combobox", { name: "Sort" }).options].map((option) => option.textContent);

    expect(document.querySelector(".price-chart")).toBeNull();
    expect(offered).not.toContain("Above price");
  });

  it("opens a panel that names the projection's source and counts the top lineups", async () => {
    await startApp();
    await tab("Players");
    await click("Edit Austin Reaves");
    const open = () => panel("Austin Reaves").textContent;

    expect(open()).toContain("as published");
    expect(open()).toContain("In 5 of the top 5 lineups");
    expect(within(panel("Austin Reaves")).queryByRole("button", { name: "Undo changes" })).toBeNull();
    await click("Lock");
    expect(within(panel("Austin Reaves")).getByRole("button", { name: "Undo changes" })).toBeDefined();
    expect(within(rowOf("Austin Reaves")).getByRole("img", { name: "Locked" })).toBeDefined();
  });

  it("marks an NFL player's floor to ceiling on the row", async () => {
    await openNfl();
    expect(headings()).toContain("Own" + "large");
    expect(within(table()).getAllByRole("img", { name: /^Floor [\d.]+, ceiling [\d.]+$/ }).length).toBeGreaterThan(0);
  });

  it("shows a Showdown player's captain salary and points as the data has them", async () => {
    await openNfl("showdown:BRZ@APX");
    await click(`Edit ${CAPTAIN.player}`);

    expect(panel(CAPTAIN.player).textContent).toContain("As captain $14.0K, 30.1 pts");
    expect(panel(CAPTAIN.player).textContent).toContain("from ETR");
    await click("Captain");
    expect(within(rowOf(CAPTAIN.player)).getByText("CPT")).toBeDefined();
  });
});

describe("slate details", () => {
  it("explains the floor to ceiling bar only where rows can have one", async () => {
    await openNfl();
    const bar = () => screen.queryByText("Floor to ceiling; the mark is the projection");
    await act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name: "Lineup" })); });
    expect(bar()).not.toBeNull();

    await chooseSlate("showdown:BRZ@APX");

    expect(bar()).toBeNull();
  });
});

describe("Mine with Built-in's players and another captain", () => {
  it("says the captain differs", async () => {
    await openNfl("showdown:BRZ@APX", SIX);
    SolvingWorker.all.filter((worker) => !worker.terminated).forEach((worker) => worker.finish());
    await act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name: "Lineup" })); });
    const lineup = () => within(screen.getByRole("table", { name: /lineup$/ })).getAllByRole("button", { name: /^Edit / });
    const second = lineup()[1].getAttribute("aria-label")!;
    await click(second);
    await click("Captain");
    await click("Optimize");
    act(() => SolvingWorker.last!.finish());

    const mine = lineup().map((button) => button.getAttribute("aria-label")).sort();
    await click("Built-in");
    expect(mine).toEqual(lineup().map((button) => button.getAttribute("aria-label")).sort());
    await click("Mine");
    expect(screen.getByText("Same players as Built-in, different captain")).toBeDefined();
  });
});
