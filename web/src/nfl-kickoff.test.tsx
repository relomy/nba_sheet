import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { SolvingWorker } from "./nba-test-helpers";
import { parseNflFile } from "./nfl";
import { gameLabel, nflSlate, showdownKey } from "./nfl-lineup";
import { NflView } from "./NflView";

type Row = Record<string, unknown>;
let files: Record<string, unknown>;

beforeEach(() => {
  localStorage.clear();
  SolvingWorker.all = [];
  files = { "/api/nfl/main": main, "/api/nfl/showdown": showdown };
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(files[url])));
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const show = async () => { render(<NflView />); await settle(); };
const onPhone = () => vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 700px)", addEventListener: () => {}, removeEventListener: () => {} }));
const withRows = (file: { players: Row[] }, change: (row: Row) => Row) => ({ ...file, players: file.players.map(change) });
const secondLine = (table: string, name: string) => within(screen.getByRole("table", { name: table })).getByRole("button", { name: `Edit ${name}` }).closest("tr")!.querySelector("small")!.textContent;
const lineupLines = () => within(screen.getByRole("table", { name: "Built-in lineup" })).getAllByRole("button", { name: /^Edit / }).map((button) => button.closest("tr")!.querySelector("small")!.textContent!);
const tab = (name: string) => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name })); });
const solved = async () => { await settle(); for (const worker of SolvingWorker.all.filter((each) => !each.terminated)) worker.finish(); await settle(); };
const QB = main.players.find((row) => row.position === "QB")!;

describe("the file", () => {
  it("keeps a kickoff, and reads an older file without one", () => {
    expect(parseNflFile(main, "main").players[0].kickoff).toBe(QB.kickoff);
    const old = withRows(main, ({ kickoff: _kickoff, ...row }) => row);
    expect(parseNflFile(old, "main").players.every((row) => !("kickoff" in row))).toBe(true);
  });
  it("drops a kickoff that is not a time", () => {
    expect("kickoff" in parseNflFile(withRows(main, (row) => ({ ...row, kickoff: "tonight" })), "main").players[0]).toBe(false);
  });
  it("gives a slate the same version with or without kickoffs, so saved edits stay", () => {
    const old = withRows(main, ({ kickoff: _kickoff, ...row }) => row);
    expect(nflSlate(parseNflFile(main, "main"), "main").version).toBe(nflSlate(parseNflFile(old, "main"), "main").version);
  });
});

describe("a Showdown slate's label", () => {
  const players = parseNflFile(showdown, "showdown").players;
  it("names its time in ET after a two-team matchup", () => {
    expect(gameLabel("BRZ@APX", players)).toBe("APX / BRZ · Sun 1:00 PM ET");
  });
  it("has no separator when the kickoff is unknown", () => {
    const bare = parseNflFile(withRows(showdown, ({ kickoff: _kickoff, ...row }) => row), "showdown").players;
    expect(gameLabel("BRZ@APX", bare)).toBe("APX / BRZ");
  });
  it("shows no time for any other number of teams", () => {
    const three = players.map((row, index) => (index === 0 ? { ...row, team: "ZZZ" } : row));
    expect(gameLabel("BRZ@APX", three)).toBe("BRZ@APX");
    expect(gameLabel("BRZ@APX", players.filter((row) => row.team === "APX"))).toBe("BRZ@APX");
  });
  it("is in the picker and the details, with no time on the rows", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(Date.parse("2026-12-19T00:00:00Z"));
    await show();
    fireEvent.change(screen.getByRole("combobox", { name: "Slate" }), { target: { value: showdownKey("BRZ@APX") } });
    await solved();
    expect(screen.getByRole("option", { name: "APX / BRZ · Sun 1:00 PM ET" })).toBeTruthy();
    const roster = screen.getByRole("table", { name: "Built-in lineup" });
    expect(roster.textContent).not.toMatch(/PM|AM/);
    expect(screen.getByRole("combobox", { name: "Slate" }).closest("div")!.textContent).toContain("APX / BRZ · Sun 1:00 PM ET");
  });
});

describe("kickoff times on Main rows", () => {
  const sunday = (row: Row) => ({ ...row, kickoff: "2026-12-20T21:25:00+00:00" });

  it("names the day on every row when the games fall on two ET dates, on both tabs", async () => {
    onPhone();
    await show();
    await solved();
    await tab("Players");
    expect(secondLine("Players", QB.player)).toMatch(/ · (Sun|Mon) \d+:\d\d[ap]$/);
    await tab("Lineup");
    expect(lineupLines().every((line) => / · (Sun|Mon) \d+:\d\d[ap]$/.test(line))).toBe(true);
  });

  it("leaves the day out when every game is on one ET date, and never says ET", async () => {
    files["/api/nfl/main"] = withRows(main, sunday);
    await show();
    await solved();
    await tab("Lineup");
    const lines = lineupLines();
    expect(lines.length).toBeGreaterThan(0);
    expect(lines.every((line) => / · 4:25 PM$/.test(line) && !line.includes("ET"))).toBe(true);
  });

  it("uses the short form on a phone", async () => {
    onPhone();
    files["/api/nfl/main"] = withRows(main, sunday);
    await show();
    await tab("Players");
    expect(secondLine("Players", QB.player)).toMatch(/ · 4:25p$/);
  });

  it("shows no time or separator for a row without a kickoff", async () => {
    onPhone();
    files["/api/nfl/main"] = withRows(main, ({ kickoff: _kickoff, ...row }) => row);
    await show();
    await tab("Players");
    expect(secondLine("Players", QB.player)).not.toContain("·");
  });

  it("marks Main's lineup table, so its second line and slot column can give the kickoff room", async () => {
    await show();
    await solved();
    expect(screen.getByRole("table", { name: "Built-in lineup" }).classList.contains("nfl-roster-main")).toBe(true);
    fireEvent.change(screen.getByRole("combobox", { name: "Slate" }), { target: { value: showdownKey("BRZ@APX") } });
    await solved();
    expect(screen.getByRole("table", { name: "Built-in lineup" }).classList.contains("nfl-roster-main")).toBe(false);
  });

  it("puts the time after the opponent on a wide screen", async () => {
    files["/api/nfl/main"] = withRows(main, sunday);
    await show();
    await tab("Players");
    const row = screen.getAllByTitle(QB.player)[0].closest("tr")!;
    expect(within(row).getByText(/^(vs|@) \w+ · 4:25 PM$/)).toBeTruthy();
  });
});
