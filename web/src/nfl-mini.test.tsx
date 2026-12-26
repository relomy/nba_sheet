import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";
import mini from "../fixtures/synthetic-nfl-mini.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { parseNflFile } from "./nfl";
import { fetchNfl } from "./nfl-loader";
import { NflSlatePicker } from "./NflSlatePicker";
import { SolvingWorker } from "./nba-test-helpers";
import { NflView } from "./NflView";

type Row = Record<string, unknown>;
const SATURDAY_LAST = "2099-01-03T22:00:00+00:00";
const EARLY_LAST = "2099-01-04T18:00:00+00:00";
const AFTERNOON_LAST = "2099-01-04T21:25:00+00:00";
let files: Record<string, unknown>;

/** The fixture with each slate's rows given that kickoff, or none when it is undefined. */
const slates = (kickoffs: Record<string, string | undefined>) => ({
  ...mini,
  players: mini.players.map(({ kickoff: _kickoff, ...row }: Row) => {
    const kickoff = kickoffs[row.slate as string];
    return kickoff ? { ...row, kickoff } : row;
  }),
});

beforeEach(() => {
  localStorage.clear();
  SolvingWorker.all = [];
  vi.stubEnv("DEV", false);
  files = { "/api/nfl/main": main, "/api/nfl/mini": mini, "/api/nfl/showdown": showdown };
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.setSystemTime(Date.parse("2099-01-03T15:00:00Z"));
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (files[url] instanceof Response ? (files[url] as Response).clone() : files[url] === undefined ? new Response("", { status: 404 }) : Response.json(files[url]))));
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
const show = async () => { render(<NflView />); await settle(); };
const menu = () => screen.getByRole<HTMLSelectElement>("combobox", { name: "Slate" });
const choose = async (value: string) => { await act(async () => { fireEvent.change(menu(), { target: { value } }); }); await settle(); };
const group = (label: string) => within(menu()).queryByRole("group", { name: label });
const names = (label: string) => within(group(label)!).getAllByRole("option").map((option) => option.textContent);
/** Answers every solve asked for and not yet answered or cancelled. */
const solveAll = () => { for (const worker of SolvingWorker.all.filter((each) => !each.terminated)) worker.finish(); };
const tick = (ms: number) => act(async () => { vi.advanceTimersByTime(ms); });
const onPhone = () => vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 700px)", addEventListener: () => {}, removeEventListener: () => {} }));

describe("other slates in the menu", () => {
  it("sit in a group between Main and Showdown, named from the file", async () => {
    await show();

    expect(within(menu()).getAllByRole("group").map((item) => item.getAttribute("label"))).toEqual(["Other slates", "Showdown"]);
    expect(names("Other slates")).toEqual(["Saturday", "Early Slate", "Afternoon Slate"]);
    expect(within(menu()).getAllByRole("option")[0].textContent).toBe("Main slate");
  });

  it("each stay until their last kickoff, and are gone from a fresh page after it", async () => {
    files["/api/nfl/mini"] = slates({ "Early Slate": EARLY_LAST, "Afternoon Slate": AFTERNOON_LAST, Saturday: SATURDAY_LAST });
    vi.setSystemTime(Date.parse(SATURDAY_LAST) - 1);
    await show();
    expect(names("Other slates")).toEqual(["Saturday", "Early Slate", "Afternoon Slate"]);
    cleanup();

    vi.setSystemTime(Date.parse(SATURDAY_LAST));
    await show();
    expect(names("Other slates")).toEqual(["Early Slate", "Afternoon Slate"]);
  });

  it("use the latest known kickoff when only some are known, and leave out a slate with none", async () => {
    const [first] = mini.players.filter((row: Row) => row.slate === "Early Slate");
    files["/api/nfl/mini"] = {
      ...mini,
      players: mini.players.map(({ kickoff, ...row }: Row) => (row.slate === "Saturday" ? row : row.slate === "Early Slate" && row.team !== first.team ? row : { ...row, kickoff })),
    };
    vi.setSystemTime(Date.parse(EARLY_LAST) - 1000);
    await show();

    expect(names("Other slates")).toEqual(["Early Slate", "Afternoon Slate"]);
    cleanup();
    vi.setSystemTime(Date.parse(EARLY_LAST) + 1000);
    await show();
    expect(names("Other slates")).toEqual(["Afternoon Slate"]);
  });

  it("go by first kickoff, then name, with the one on screen last when its kickoffs are no longer known", async () => {
    const file = parseNflFile(slates({ "Early Slate": EARLY_LAST, "Afternoon Slate": EARLY_LAST }), "mini");
    render(<NflSlatePicker value="mini:Saturday" mini={{ status: "loaded", file }} showdown={undefined} now={Date.now()} onChange={() => {}} />);

    expect(names("Other slates")).toEqual(["Afternoon Slate", "Early Slate", "Saturday"]);
  });

  it.each([
    ["every slate is over", () => vi.setSystemTime(Date.parse(AFTERNOON_LAST) + 1)],
    ["no kickoff is known", () => { files["/api/nfl/mini"] = slates({}); }],
    ["nothing is uploaded", () => { files["/api/nfl/mini"] = new Response("", { status: 404 }); }],
    ["the file cannot be read", () => { files["/api/nfl/mini"] = new Response("no", { status: 500 }); }],
    ["the file is broken", () => { files["/api/nfl/mini"] = { version: 7 }; }],
  ])("have no group, and nothing says so, when %s", async (_case, arrange) => {
    arrange();
    await show();

    expect(group("Other slates")).toBeNull();
    expect(group("Showdown")).not.toBeNull();
    expect(within(menu()).getAllByRole("option")[0].textContent).toBe("Main slate");
    expect(screen.queryByText(/other slates/i)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("an other slate on screen", () => {
  it("builds a lineup from Main's roster, with one Own and no floor", async () => {
    await show();
    await choose("mini:Early Slate");

    solveAll();
    expect(menu().value).toBe("mini:Early Slate");
    const roster = within(screen.getByRole("table", { name: "Built-in lineup" })).getAllByRole("button", { name: /^Edit / });
    expect(roster).toHaveLength(9);
    const headers = within(screen.getByRole("table", { name: "Built-in lineup" })).getAllByRole("columnheader").map((header) => header.textContent);
    expect(headers).toEqual(["Slot", "Player", "Salary/$1K", "Projceil", "Own"]);
  });

  it("lists the players with Own and no floor or field-size ownership", async () => {
    await show();
    await choose("mini:Saturday");
    await act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NFL view" })).getByRole("button", { name: "Players" })); });

    const headers = within(screen.getByRole("table", { name: "Players" })).getAllByRole("columnheader").map((header) => header.textContent);
    expect(headers).toEqual(["Player", "Pos", "Team", "Opp", "Salary", "Proj ↓", "Value", "Own", "Ceiling"]);
    expect(screen.queryByText(/small own|large own|floor/i)).toBeNull();
  });

  it("is never taken away when its last kickoff passes, and leaves the menu once another slate is chosen", async () => {
    files["/api/nfl/mini"] = slates({ "Early Slate": EARLY_LAST, "Afternoon Slate": AFTERNOON_LAST, Saturday: SATURDAY_LAST });
    vi.setSystemTime(Date.parse(SATURDAY_LAST) - 30_000);
    await show();
    await choose("mini:Saturday");

    await tick(60_000);

    expect(menu().value).toBe("mini:Saturday");
    expect(names("Other slates")).toEqual(["Saturday", "Early Slate", "Afternoon Slate"]);
    await choose("main");
    expect(names("Other slates")).toEqual(["Early Slate", "Afternoon Slate"]);
  });

  it("shows its own list's update time, not the latest one", async () => {
    await show();
    await choose("mini:Saturday");

    expect(document.querySelector(".sheet-fresh time")!.getAttribute("datetime")).toBe("2026-12-26T18:48:07+00:00");
  });

  it("is kept apart from the others: each has its own lineup state", async () => {
    await show();
    await choose("mini:Early Slate");
    solveAll();
    const early = within(screen.getByRole("table", { name: "Built-in lineup" })).getAllByRole("button", { name: /^Edit / }).map((button) => button.textContent);
    await choose("mini:Saturday");
    solveAll();
    const saturday = within(screen.getByRole("table", { name: "Built-in lineup" })).getAllByRole("button", { name: /^Edit / }).map((button) => button.textContent);

    expect(screen.getAllByRole("table", { name: "Built-in lineup" })).toHaveLength(1);
    expect(saturday).not.toEqual(early);
    expect(localStorage.getItem("nfl-slate")).toBe("mini:Saturday");
  });

  it("is shown by name on a phone", async () => {
    onPhone();
    await show();
    await choose("mini:Afternoon Slate");

    expect(menu().selectedOptions[0].textContent).toBe("Afternoon Slate");
  });
});

describe("a remembered other slate", () => {
  it("opens while it is listed", async () => {
    localStorage.setItem("nfl-slate", "mini:Early Slate");
    await show();

    expect(menu().value).toBe("mini:Early Slate");
  });

  it.each([
    ["over", () => vi.setSystemTime(Date.parse(AFTERNOON_LAST) + 1)],
    ["missing from the file", () => { files["/api/nfl/mini"] = { ...mini, players: mini.players.filter((row: Row) => row.slate !== "Early Slate") }; }],
    ["not uploaded", () => { files["/api/nfl/mini"] = new Response("", { status: 404 }); }],
    ["unreadable", () => { files["/api/nfl/mini"] = new Response("no", { status: 500 }); }],
  ])("opens Main when it is %s", async (_case, arrange) => {
    localStorage.setItem("nfl-slate", "mini:Early Slate");
    arrange();
    await show();

    solveAll();
    expect(menu().value).toBe("main");
    expect(screen.getByRole("table", { name: "Built-in lineup" })).toBeDefined();
  });
});

describe("the other slates file", () => {
  it("is read from its own route, with each row's slate and list time", async () => {
    const result = await fetchNfl("mini");

    expect(vi.mocked(fetch).mock.calls[0][0]).toBe("/api/nfl/mini");
    expect(result.status).toBe("loaded");
    const file = (result as { file: { players: Row[] } }).file;
    expect(file.players.every((row) => typeof row.slate === "string" && typeof row.updated_at === "string")).toBe(true);
    expect(file.players.some((row) => "floor" in row || "small_own" in row)).toBe(false);
  });

  it("shows labelled example data on the dev server when nothing is uploaded", async () => {
    vi.stubEnv("DEV", true);
    files["/api/nfl/mini"] = new Response("", { status: 404 });

    expect((await fetchNfl("mini")).status).toBe("example");
  });

  it("is refused when it is another source's file", async () => {
    files["/api/nfl/mini"] = { ...mini, source: "Main" };

    expect((await fetchNfl("mini")).status).toBe("failed");
  });
});
