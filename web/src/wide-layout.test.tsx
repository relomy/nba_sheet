import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { changeBar, click, emptyMine, lineupNames, onWide, playerNames, pressed, projection, resetPage, skeletonTables, startApp, tab, type } from "./nba-test-helpers";

beforeEach(() => { resetPage(); vi.spyOn(console, "error").mockImplementation(() => {}); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const table = (name: string) => screen.queryByRole("table", { name });
const inLineup = (name: string) => within(table("Built-in lineup")!).getByRole("button", { name: `Edit ${name}` });
const inPlayers = (name: string) => within(table("Players")!).getByRole("button", { name: `Edit ${name}` });
const headings = () => within(table("Players")!).getAllByRole("columnheader").map((header) => header.textContent);

describe("row descriptions", () => {
  it("are told apart between the lineup and the players beside it", async () => {
    onWide();
    await startApp();

    const ids = [...document.querySelectorAll("[id]")].map(({ id }) => id);
    expect(ids.length).toBeGreaterThan(8);
    expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
  });
});

describe("side by side", () => {
  it("shows the lineup and the players at once, with none of the phone's choices", async () => {
    onWide();
    await startApp();

    expect(lineupNames("Built-in")).toHaveLength(8);
    expect(playerNames()).toHaveLength(28);
    expect(screen.queryByRole("group", { name: "NBA view" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Open NBA on", hidden: true })).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Sort" })).toBeNull();
    expect(screen.getByRole("combobox", { name: "Team" })).toBeDefined();
  });

  it("gives the players their own columns, sorted by their headings", async () => {
    onWide();
    await startApp();

    expect(headings()).toEqual(["Pos", "28 players", "Salary", "Pts/$1K", "Own", "Min", "Top 5", "Proj ↓"]);
    await click("Player");
    expect(playerNames()[0]).toBe("Austin Reaves");
    await click("Salary");
    expect(playerNames()[0]).toBe("Nikola Jokic");
    for (const name of ["Position", "Points per $1K", "Projection", "Minutes", "Ownership", "Top lineups"]) expect(screen.getByRole("button", { name })).toBeDefined();
  });

  it("opens a player in the list they were picked from, and in no other", async () => {
    onWide();
    await startApp();

    await act(async () => { fireEvent.click(inPlayers("Austin Reaves")); });
    expect(inPlayers("Austin Reaves").getAttribute("aria-expanded")).toBe("true");
    expect(inLineup("Austin Reaves").getAttribute("aria-expanded")).toBe("false");
    await act(async () => { fireEvent.click(inLineup("Austin Reaves")); });
    expect(inLineup("Austin Reaves").getAttribute("aria-expanded")).toBe("true");
    expect(screen.getAllByRole("group", { name: "Edit Austin Reaves" })).toHaveLength(1);
  });

  it("keeps the open player, the filters and the edits when the window narrows and widens", async () => {
    const window = onWide();
    await startApp();
    await type(screen.getByRole("searchbox", { name: "Search players" }), "cam");
    await act(async () => { fireEvent.click(inPlayers("Cam Thomas")); });
    await click("Lock");

    await window.narrow();

    expect(pressed("NBA view")).toBe("Players");
    expect(projection("Cam Thomas")).toBeDefined();
    expect(screen.getByRole<HTMLInputElement>("searchbox", { name: "Search players" }).value).toBe("cam");
    expect(changeBar()).toContain("1 change");

    await window.widen();

    expect(inPlayers("Cam Thomas").getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole<HTMLInputElement>("searchbox", { name: "Search players" }).value).toBe("cam");
  });

  it("offers no way to the players page from an empty Mine, since they are beside it", async () => {
    onWide();
    await startApp();
    await click("Mine");

    expect(emptyMine()).not.toBeNull();
    expect(screen.queryByRole("button", { name: "Choose players" })).toBeNull();
  });

  it("returns focus to the lineup's tabs when a reset removes the card", async () => {
    onWide();
    await startApp();
    await act(async () => { fireEvent.click(inPlayers("Cam Thomas")); });
    await click("Exclude");
    await click("Reset");

    expect(document.activeElement).toBe(within(screen.getByRole("group", { name: "Lineup shown" })).getByRole("button", { name: "Built-in" }));
  });

  it("shows both halves coming while loading", async () => {
    vi.useFakeTimers();
    onWide();
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    vi.doMock("react-dom/client", async () => vi.importActual("react-dom/client"));
    await act(async () => { await import("./main"); });
    await act(async () => { vi.advanceTimersByTime(400); });

    expect(skeletonTables()).toHaveLength(2);
    // The search, team and positions keep their row, unseen, so nothing moves when the data arrives.
    expect(screen.queryByRole("searchbox")).toBeNull();
    const chips = screen.getAllByRole<HTMLButtonElement>("button", { hidden: true }).filter((button) => button.disabled);
    expect(chips).toHaveLength(6);
    for (const control of [screen.getByRole("searchbox", { hidden: true }), screen.getByRole("combobox", { hidden: true }), ...chips]) {
      expect(getComputedStyle(control).visibility).toBe("hidden");
    }
  });

  it("names every player in full, never by initial", async () => {
    onWide();
    await startApp();

    const players = table("Players")!;
    expect(players.textContent).toContain("Austin Reaves");
    expect(players.querySelector(".sheet-name-short")).toBeNull();
  });

  it("falls back to Projection for a sort only the phone offers, and says so on the heading", async () => {
    const window = onWide();
    await window.narrow();
    await startApp();
    await tab("Players");
    await type(screen.getByRole("combobox", { name: "Sort" }), "above");

    await window.widen();

    expect(headings().at(-1)).toBe("Proj ↓");
    expect(within(table("Players")!).getByRole("button", { name: "Projection" }).closest("th")!.getAttribute("aria-sort")).toBe("descending");
    expect(playerNames()[0]).toBe("Nikola Jokic");
  });

  it("keeps the tabs below 1100px", async () => {
    await startApp();
    expect(table("Players")).toBeNull();
    await tab("Players");
    expect(table("Built-in lineup")).toBeNull();
  });
});

describe("the large chart", () => {
  const chart = () => document.querySelector<HTMLElement>(".price-chart")!;
  const dot = (name: string) => chart().querySelector(`[data-dot="${example.players.find((player) => player.name === name)!.id}"]`)!;
  const touchAndEdit = async (name: string) => {
    await act(async () => { fireEvent(chart().querySelector("svg")!, new MouseEvent("pointerdown", { clientX: Number(dot(name).getAttribute("cx")), clientY: Number(dot(name).getAttribute("cy")), bubbles: true })); });
    await act(async () => { fireEvent.click(within(chart()).getByText("Edit")); });
  };

  it("brings a lineup player's panel into view when opened from the chart", async () => {
    const shown: Element[] = [];
    Element.prototype.scrollIntoView = function (this: Element) { shown.push(this); };
    onWide();
    await startApp();

    await touchAndEdit("Austin Reaves");

    const panel = within(table("Built-in lineup")!).getByRole("group", { name: "Edit Austin Reaves" });
    expect(shown).toEqual([panel.closest("tr")]);
    delete (Element.prototype as Partial<Element>).scrollIntoView;
  });

  it("keeps focus off the chart's Edit button, which screen readers never reach", async () => {
    onWide();
    await startApp();
    await act(async () => { fireEvent(chart().querySelector("svg")!, new MouseEvent("pointerdown", { clientX: Number(dot("Austin Reaves").getAttribute("cx")), clientY: Number(dot("Austin Reaves").getAttribute("cy")), bubbles: true })); });

    // A prevented mousedown gives a button no focus.
    expect(fireEvent.mouseDown(within(chart()).getByText("Edit"))).toBe(false);
  });

  it("names the lineup's players and nobody else", async () => {
    onWide();
    await startApp();
    const names = [...chart().querySelectorAll(".pc-name")].map((label) => label.textContent);

    expect(names.length).toBeGreaterThanOrEqual(5);
    const surnames = lineupNames("Built-in").map((name) => name.replace(/ (Jr\.|III)$/, "").split(" ").pop());
    for (const name of names) expect(surnames).toContain(name);
  });

  it("opens a player's row in the list that has it", async () => {
    onWide();
    await startApp();
    await touchAndEdit("Austin Reaves");
    expect(inLineup("Austin Reaves").getAttribute("aria-expanded")).toBe("true");
    const benched = example.players.find((player) => !lineupNames("Built-in").includes(player.name))!.name;

    await touchAndEdit(benched);

    expect(inPlayers(benched).getAttribute("aria-expanded")).toBe("true");
  });
});
