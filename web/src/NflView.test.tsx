import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { chooseSlate, slateRows } from "./slate-menu-test-helpers";
import main from "../fixtures/synthetic-nfl-small-main.json";
import showdown from "../fixtures/synthetic-nfl-small-showdown.json";
import { NflView } from "./NflView";
import { onWide, SolvingWorker } from "./nba-test-helpers";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });
// These read the players table, so NFL opens on it. No solve is finished here (nfl-flow.test.tsx does that).
beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("nfl-open-tab", "players");
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  vi.spyOn(console, "error").mockImplementation(() => {});
});

const routes = (answers: Record<string, () => Response>) => vi.stubGlobal("fetch", vi.fn(async (url: string) => answers[url]()));
const show = async () => { render(<NflView />); await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
const players = () => within(screen.getByRole("table", { name: "Players" }));
const names = () => players().getAllByRole("row").slice(1).map((row) => (row.querySelector(".sheet-name-full") ?? row.querySelector(".sheet-name"))!.textContent);
/** Each column heading's accessible name. */
const headings = () => players().getAllByRole("columnheader").map((header) => {
  const [button, other] = header.querySelectorAll("button");
  return button && !other ? button.getAttribute("aria-label") : header.textContent;
});
const rowOf = (player: string) => players().getAllByTitle(player)[0].closest("tr")!;
const secondLine = (player: string) => rowOf(player).querySelector(".lt-sub")!.textContent;
const range = (player: string) => within(rowOf(player)).queryByRole("img", { name: /^Floor/ })?.getAttribute("aria-label");
const cellOf = (player: string, heading: string) => within(rowOf(player)).getAllByRole("cell")[headings().indexOf(heading)];
const header = (name: string) => screen.getByRole("button", { name }).closest("th")!;
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const choose = (label: string, value: string) => fireEvent.change(screen.getByRole("combobox", { name: label }), { target: { value } });
/** Picks a Showdown game from the slate menu. */
const game = (name: string) => chooseSlate(`showdown:${name}`);
const onPhone = () => vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 700px)", addEventListener: () => {}, removeEventListener: () => {} }));
const serve = (mainFile: unknown = main, showdownFile: unknown = showdown) => routes({ "/api/nfl/main": () => Response.json(mainFile), "/api/nfl/showdown": () => Response.json(showdownFile) });
/** The Showdown example with every row of one slate given the same ownership fields. */
const owned = (slate: string, fields: Record<string, number | null>) => ({ ...showdown, players: showdown.players.map((player) => (player.slate === slate ? { ...player, ...fields } : player)) });

describe("the NFL view with uploaded data", () => {
  beforeEach(() => { onWide(); routes({ "/api/nfl/main": () => Response.json(main), "/api/nfl/showdown": () => Response.json(showdown) }); });

  it("shows one column per Main field on a wide screen, blank ownership as a dash and zeros as zero", async () => {
    await show();

    expect(headings()).toEqual(["Position", "Player", "Salary", "Points per $1K", "Small own", "Large own", "Floor to ceiling", "Projection"]);
    expect(range("Made Up Runner")).toBeUndefined();
    expect(cellOf("Made Up Runner", "Small own").textContent).toBe("–");
    expect(range("Zed Receiver")).toMatch(/^Floor 0\.0, ceiling /);
    expect(cellOf("Zed Receiver", "Small own").textContent).toBe("0.0%");
    expect(cellOf("Sample Quarterback", "Salary").textContent).toBe("$8.8K");
    expect(cellOf("Sample Quarterback", "Points per $1K").textContent).toBe("2.56");
    expect(screen.queryByRole("combobox", { name: "Sort" })).toBeNull();
  });

  it("keeps a blank salary blank and shows a zero salary as zero", async () => {
    serve({ ...main, players: main.players.map((player) => (
      player.player === "Made Up Runner" ? { ...player, salary: null } : player.player === "Zed Receiver" ? { ...player, salary: 0 } : player)) });
    await show();

    expect(cellOf("Made Up Runner", "Salary").textContent).toBe("");
    expect(cellOf("Zed Receiver", "Salary").textContent).toBe("$0.0K");
  });

  it("marks an away opponent with @ and a home opponent with vs", async () => {
    serve({ ...main, players: main.players.map((player) => (player.player === "Zed Receiver" ? { ...player, opponent: "@KC" } : player)) });
    await show();

    expect(secondLine("Zed Receiver")).toBe("WR DEN @ KC");
    expect(secondLine("Sample Quarterback")).toContain("vs DEN");
    cleanup();
    onPhone();
    await show();
    expect(rowOf("Zed Receiver").querySelector(".lt-sub")!.textContent).toBe("WR DEN @ KC");
    expect(screen.queryByText(/vs @/)).toBeNull();
  });

  it("shows the age and exact time, telling ETR's time from when we fetched it", async () => {
    vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-12-18T02:40:00+00:00"));
    await show();
    const fresh = () => document.querySelector(".sheet-fresh")!.textContent;
    const timeline = () => [...document.querySelectorAll(".fresh-rows")].find((list) => !list.closest("[hidden]"))!.textContent;
    expect(fresh()).toMatch(/ETR 2h ago$/);
    expect(timeline()).toBe("ETR updatedThe version on screen7:36 PM ET");

    await game("BUF@MIA");

    expect(fresh()).toMatch(/Fetched 2h ago$/);
    expect(timeline()).toBe("FetchedThe version on screen7:02 PM ET");
  });

  it("sorts a column when its header is clicked, blanks last", async () => {
    await show();

    fireEvent.click(screen.getByRole("button", { name: "Floor" }));
    expect(names()[0]).toBe("Sample Quarterback");
    expect(names().at(-1)).toBe("Made Up Runner");
    fireEvent.click(screen.getByRole("button", { name: /Floor/ }));
    expect(names().at(-1)).toBe("Made Up Runner");
    expect(header("Floor").getAttribute("aria-sort")).toBe("ascending");
  });

  it("searches by player", async () => {
    await show();

    fireEvent.change(screen.getByRole("searchbox", { name: "Search NFL players" }), { target: { value: "zed" } });

    expect(names()).toEqual(["Zed Receiver"]);
  });

  it("offers the positions in the data and filters by them", async () => {
    await show();
    const chips = () => within(screen.getByRole("group", { name: "Position" })).getAllByRole("button").map((chip) => chip.textContent);
    expect(chips()).toEqual(["All", "QB", "RB", "WR", "TE", "K", "DST"]);

    click("WR");
    expect(names()).toEqual(["Bartholomew Montgomery-Featherstonehaugh III", "Zed Receiver"]);

    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "quarterback" } });
    expect(screen.queryByRole("table")).toBeNull();
    click("Clear search and filters");
    expect(names()).toHaveLength(main.players.length);
  });

  it("shows one Showdown slate at a time, chosen by the user", async () => {
    await show();
    await game("BUF@MIA");

    expect(slateRows().map((row) => row.split(" · ")[0])).toEqual(["Main slate", "BUF / MIA", "DEN / KC"]);
    expect(names()).toEqual(expect.arrayContaining(["Made Up Runner", "Other Slate Kicker"]));
    expect(names()).not.toContain("Zed Receiver");
    await game("KC@DEN");
    expect(names()).toContain("Zed Receiver");
    expect(headings()).toEqual(["Position", "Player", "Salary", "Points per $1K", "Total own", "Captain own", "Ceiling", "Projection"]);
    // The captain numbers are in the open player's panel.
    fireEvent.click(players().getByRole("button", { name: "Edit Zed Receiver" }));
    expect(players().getByRole("group", { name: "Edit Zed Receiver" }).textContent).toContain("As captain $7.5K");
  });

  it("lists Showdown rows with no slate under their own option, last", async () => {
    const unslated = { ...showdown, players: showdown.players.map((player, index) => (index === 0 ? { ...player, slate: null } : player)) };
    routes({ "/api/nfl/main": () => Response.json(main), "/api/nfl/showdown": () => Response.json(unslated) });
    await show();

    expect(slateRows().map((row) => row.split(" · ")[0])).toEqual(["Main slate", "BUF / MIA", "KC@DEN", "No slate"]);
    await game("");
    expect(names()).toEqual([unslated.players[0].player]);
  });
});

describe("Showdown ownership", () => {
  const openShowdown = async (file: unknown) => { serve(main, file); await show(); await game("BUF@MIA"); };
  const note = () => screen.queryByText("Ownership hidden: all players are at 0%.");
  beforeEach(() => { onWide(); });

  it("is hidden, with its sort options, when every player in the slate is at exactly zero", async () => {
    onPhone();
    await openShowdown(owned("BUF@MIA", { total_own: 0, cpt_own: 0 }));

    expect(note()).not.toBeNull();
    expect(headings()).toEqual(["Pos", "3 players", "Salary", "Proj"]);
    const options = () => Array.from(screen.getByRole<HTMLSelectElement>("combobox", { name: "Sort" }).options).map((option) => option.value);
    expect(options()).not.toContain("total_own");
    expect(options()).not.toContain("cpt_own");

    // Decided by the whole slate: the other slate has ownership, whatever the filter shows.
    await game("KC@DEN");
    expect(note()).toBeNull();
    expect(headings()).toContain("Own");
    expect(options()).toContain("cpt_own");
  });

  it("falls back to projection when the sorted ownership column disappears", async () => {
    await openShowdown(owned("KC@DEN", { total_own: 0, cpt_own: 0 }));
    click("Total own");

    await game("KC@DEN");

    expect(headings()).not.toContain("Total own");
    expect(header("Projection").getAttribute("aria-sort")).toBe("descending");
  });

  it("stays when some values are blank, which show a dash", async () => {
    const file = owned("BUF@MIA", { total_own: 0, cpt_own: 0 });
    await openShowdown({ ...file, players: file.players.map((player) => (player.player === "Made Up Runner" ? { ...player, cpt_own: null } : player)) });

    expect(note()).toBeNull();
    expect(cellOf("Made Up Runner", "Captain own").textContent).toBe("–");
    expect(cellOf("Made Up Runner", "Total own").textContent).toBe("0.0%");
  });

  it("is not hidden because the filtered rows are at zero", async () => {
    const file = owned("BUF@MIA", { total_own: 0, cpt_own: 0 });
    await openShowdown({ ...file, players: file.players.map((player) => (player.player === "Made Up Runner" ? { ...player, total_own: 12 } : player)) });

    click("TE");

    expect(note()).toBeNull();
    expect(headings()).toContain("Total own");
  });
});

describe("the NFL view on a phone", () => {
  beforeEach(() => { onPhone(); serve(); });

  it("stacks the second field of a column, naming it for assistive technology", async () => {
    await show();
    const range = (player: string) => within(rowOf(player)).queryByRole("img", { name: /^Floor/ })?.getAttribute("aria-label");

    expect(headings()).toEqual(["Pos", `${main.players.length} players`, "Salary", "Own", "Proj"]);
    expect(cellOf("Sample Quarterback", "Proj").textContent).toBe("22.530.0");
    expect(range("Sample Quarterback")).toBe("Floor 12.0, ceiling 30.0");
    expect(cellOf("Sample Quarterback", "Own").textContent).toBe("14.4%15.2%");
    expect(range("Made Up Runner")).toBeUndefined();

    await game("KC@DEN");
    expect(cellOf("Zed Receiver", "Salary").textContent).toMatch(/^\$5\.0K\$5,000Points per \$1K /);
    expect(cellOf("Zed Receiver", "Own").textContent).toBe("0.0%3.5%");
  });

  it("sorts by a stacked field from the menu, and its header reverses it", async () => {
    await show();

    choose("Sort", "floor");

    expect(names()[0]).toBe("Sample Quarterback");
    expect(names().at(-1)).toBe("Made Up Runner");
    expect(header("Proj").getAttribute("aria-sort")).toBe("descending");
    expect(screen.getByRole("button", { name: "Proj" }).getAttribute("aria-description")).toBe("Sorted by Floor");
    // The figure under each projection is the one sorted by.
    expect(cellOf("Sample Quarterback", "Proj").textContent).toBe("22.512.0");
    click("Proj");
    expect(header("Proj").getAttribute("aria-sort")).toBe("ascending");
    expect(names()[0]).toBe("Zed Receiver");
    expect(names().at(-1)).toBe("Made Up Runner");
  });

  it("shortens a name on screen and keeps the full name for assistive technology", async () => {
    await show();

    const cell = rowOf("Bartholomew Montgomery-Featherstonehaugh III").querySelector(".lt-who")!;

    expect(cell.querySelector(".sheet-name-short")!.textContent).toBe("B. Montgomery-Featherstonehaugh III");
    expect(cell.querySelector(".sheet-name-short")!.getAttribute("aria-hidden")).toBe("true");
    expect(cell.querySelector(".sheet-name-full")!.hasAttribute("aria-hidden")).toBe(false);
    expect(cell.querySelector("small")!.textContent).toBe("WR DEN vs KC");
  });
});

describe("the NFL view without data", () => {
  it("says nothing is uploaded on the deployed site and never shows example data", async () => {
    vi.stubEnv("DEV", false);
    routes({ "/api/nfl/main": () => new Response("", { status: 404 }), "/api/nfl/showdown": () => new Response("", { status: 404 }) });

    await show();

    expect(screen.getByRole("heading", { name: "No main slate yet" })).toBeDefined();
    expect(screen.queryByText("Sample Quarterback")).toBeNull();
    expect(screen.queryByText(/Example data/)).toBeNull();
  });

  it("labels example data on the dev server", async () => {
    routes({ "/api/nfl/main": () => new Response("", { status: 404 }), "/api/nfl/showdown": () => new Response("", { status: 404 }) });

    await show();

    // The example is imported on demand, which can take longer than show() waits.
    expect(await screen.findByText("Example data", {}, { timeout: 4000 })).toBeDefined();
    expect(screen.getByText("made-up players")).toBeDefined();
    // The dev server's example is larger than the uploaded files these tests serve: it has legal lineups.
    expect(screen.getByText("APX Anvils")).toBeDefined();
  });

  it("reports one source's failure without losing the other", async () => {
    routes({ "/api/nfl/main": () => new Response("", { status: 500 }), "/api/nfl/showdown": () => Response.json(showdown) });

    await show();
    expect(screen.getByRole("alert").textContent).toContain("Couldn't load the projections");
    await game("BUF@MIA");

    expect(screen.getByText("Made Up Runner")).toBeDefined();
  });

  it("loads a failed source again when the user retries", async () => {
    let answer = () => new Response("", { status: 500 });
    routes({ "/api/nfl/main": () => answer(), "/api/nfl/showdown": () => Response.json(showdown) });
    await show();
    expect(screen.getByRole("alert")).toBeDefined();

    answer = () => Response.json(main);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Try again" })); await new Promise((resolve) => setTimeout(resolve, 20)); });

    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Sample Quarterback")).toBeDefined();
  });
});
