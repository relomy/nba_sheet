import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { chooseSlate, chosenSlate, slateButton } from "./slate-menu-test-helpers";
import main from "../fixtures/synthetic-nfl-main.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { SolvingWorker } from "./nba-test-helpers";
import { NflView } from "./NflView";

// The dev server's examples, served as uploaded files: unlike the small ones, they have legal lineups.
const GAME = "showdown:BRZ@APX";
let files: Record<string, unknown>;

beforeEach(() => {
  localStorage.clear();
  SolvingWorker.all = [];
  files = { "/api/nfl/main": main, "/api/nfl/showdown": showdown };
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(files[url])));
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const show = async () => { render(<NflView />); await settle(); };
/** Answers every solve asked for and not yet answered or cancelled. */
const solveAll = () => {
  for (const worker of SolvingWorker.all.filter((each) => !each.terminated)) worker.finish();
};
const click = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const slate = async (key: string) => {
  await chooseSlate(key);
};
const roster = (which: "Built-in" | "Mine" = "Built-in") => within(screen.getByRole("table", { name: `${which} lineup` }))
  .getAllByRole("button", { name: /^Edit / }).map((button) => button.getAttribute("aria-label")!.slice(5));
const panel = (name: string) => within(screen.getByRole("group", { name: `Edit ${name}` }));
const inPanel = (name: string, button: string) => act(async () => { fireEvent.click(panel(name).getByRole("button", { name: button })); });
/** Slate details has its own "Players" choice, so a tab is picked from its switch. */
const playersTab = () => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name: "Players" })); });
const changes = () => screen.queryByRole("group", { name: "Changes" })?.textContent ?? "";
const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

describe("the built-in lineup", () => {
  it("shows nothing for a moment, then says it is being built; players work meanwhile", async () => {
    vi.useFakeTimers();
    try {
      render(<NflView />);
      await act(async () => { await vi.advanceTimersByTimeAsync(20); });
      const building = () => screen.queryByText("Building the best lineup…");
      expect(building()).toBeNull();
      await act(async () => { await vi.advanceTimersByTimeAsync(300); });
      expect(building()).not.toBeNull();

      await playersTab();
      expect(screen.getByRole("table", { name: "Players" })).toBeDefined();
    } finally {
      vi.useRealTimers();
    }
  });

  it("is solved for the slate on screen, from the untouched projections", async () => {
    await show();
    solveAll();
    expect(roster()).toHaveLength(9);
    await slate(GAME);
    await settle();
    solveAll();
    expect(roster()).toHaveLength(6);
  });

  it("shows a dash for an ownership the file doesn't give", async () => {
    await show();
    solveAll();
    const row = screen.getByRole("button", { name: "Edit Sorrel Placeholder" }).closest("tr")!;

    expect(within(row).getAllByRole("cell")[3].textContent).toBe("––");
  });

  it("says so when the slate has no legal lineup, and keeps the players usable", async () => {
    files["/api/nfl/showdown"] = { ...showdown, players: showdown.players.filter((player) => player.team === "BRZ") };
    await show();
    await slate(GAME);
    solveAll();

    expect(screen.getByText("No legal lineup can be built from these projections.")).toBeDefined();
    await click("Choose players");
    expect(screen.getByRole("table", { name: "Players" })).toBeDefined();
  });

  it("is refused for duplicate rows, with the projections still shown", async () => {
    const twice = showdown.players.find((player) => player.slate === "BRZ@APX")!;
    files["/api/nfl/showdown"] = { ...showdown, players: [...showdown.players, twice] };
    await show();
    await slate(GAME);

    expect(screen.getByText(new RegExp(`${twice.player} is listed twice`))).toBeDefined();
    await click("See players");
    expect(screen.getAllByTitle(twice.player)).toHaveLength(2);
    expect(screen.queryByRole("button", { name: `Edit ${twice.player}` })).toBeNull();
  });
});

describe("exporting a lineup", () => {
  it("names the file after ETR's slate value, not the matchup label", async () => {
    const names: string[] = [];
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
    await show();
    await slate(GAME);
    await settle();
    solveAll();

    await click("Export CSV");

    expect(names).toEqual(["recommended-nfl-BRZ-APX-lineup.csv"]);
  });
});

describe("each slate's own lineup", () => {
  const editCaptain = async () => {
    await slate(GAME);
    solveAll();
    const [captain, second] = roster();
    await click(`Edit ${second}`);
    await inPanel(second, "Captain");
    await click("Optimize");
    solveAll();
    return { captain, second };
  };

  it("keeps edits and Mine across slate changes, and edits across reloads", async () => {
    await show();
    solveAll();
    const { second } = await editCaptain();
    const mine = roster("Mine");
    expect(mine[0]).toBe(second);

    await slate("main");
    expect(changes()).toBe("");
    expect(pressed("Built-in")).toBe(true);
    await slate(GAME);
    expect(roster("Mine")).toEqual(mine);
    expect(document.activeElement).toBe(slateButton());

    cleanup();
    SolvingWorker.all = [];
    await show();
    solveAll();
    expect(chosenSlate()).toBe(GAME);
    expect(changes()).toContain("1 change");
    expect(pressed("Mine")).toBe(false);
    await click("Reset");
    expect(changes()).toBe("");
  });

  it("gives a solve that ends after the user changed slate to the slate it was for", async () => {
    await show();
    solveAll();
    const [first] = roster();
    await click(`Edit ${first}`);
    await inPanel(first, "Exclude");
    await click("Optimize");
    const asked = SolvingWorker.all.at(-1)!;

    await slate(GAME);
    solveAll();
    expect(asked.terminated).toBe(true);
    expect(changes()).toBe("");
    expect(pressed("Built-in")).toBe(true);
    await slate("main");

    expect(pressed("Mine")).toBe(true);
    expect(roster("Mine")).not.toContain(first);
  });

  it("falls back to Main when the remembered game is gone", async () => {
    localStorage.setItem("nfl-slate", "showdown:GONE@NOW");
    await show();

    expect(chosenSlate()).toBe("main");
  });

  it("opens on the tab this browser was told to", async () => {
    localStorage.setItem("nfl-open-tab", "players");
    await show();

    expect(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name: "Players" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("warns that newer data drops changes on a slate it alters, even one not on screen", async () => {
    let clock = Date.parse("2026-12-18T02:00:00Z");
    vi.spyOn(Date, "now").mockImplementation(() => clock);
    await show();
    solveAll();
    await editCaptain();
    await slate("main");
    files["/api/nfl/showdown"] = { ...showdown, time: "2030-01-01T00:00:00Z", players: showdown.players.map((player) => ({ ...player, ceiling: 1 })) };

    clock += 61_000;
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    await settle();

    const notice = () => screen.getByRole("group", { name: "Newer data" }).textContent;
    expect(notice()).toBe("Newer projectionsShowdown only. Your changes won't carry overLoad");
    await click("Load");
    await slate(GAME);
    expect(changes()).toBe("");
  });
});
