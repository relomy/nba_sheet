import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";
import showdown from "../fixtures/synthetic-nfl-showdown.json";
import { NflView } from "./NflView";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });
beforeEach(() => vi.spyOn(console, "error").mockImplementation(() => {}));

const routes = (answers: Record<string, () => Response>) => vi.stubGlobal("fetch", vi.fn(async (url: string) => answers[url]()));
const show = async () => { render(<NflView />); await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); }); };
const names = () => screen.getAllByRole("row").slice(1).map((row) => row.querySelector(".nfl-name")!.textContent);

describe("the NFL view with uploaded data", () => {
  beforeEach(() => routes({ "/api/nfl/main": () => Response.json(main), "/api/nfl/showdown": () => Response.json(showdown) }));

  it("shows the Main columns, blanks as blank and zeros as zero", async () => {
    await show();

    const headers = screen.getAllByRole("columnheader").map((header) => header.textContent);
    expect(headers).toEqual(["Player", "Pos", "Team", "Opp", "Salary", "Proj", "Pts/$1k", "Floor", "Ceiling", "Small own", "Large own"]);
    const row = (name: string) => within(screen.getByText(name).closest("tr")!).getAllByRole("cell").map((cell) => cell.textContent);
    expect(row("Made Up Runner")[7]).toBe("");
    expect(row("Made Up Runner")[9]).toBe("");
    expect(row("Zed Receiver")[7]).toBe("0");
    expect(row("Zed Receiver")[9]).toBe("0%");
    expect(row("Sample Quarterback")[4]).toBe("$8,800");
  });

  it("labels Main's time as ETR's and Showdown's as when we fetched it", async () => {
    await show();
    expect(screen.getByText(/^ETR updated Dec 17, 2026, 7:36 PM ET/)).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Showdown" }));

    expect(screen.getByText(/^Fetched by us Dec 17, 2026, 7:02 PM ET/)).toBeDefined();
  });

  it("sorts a column when its header is clicked, blanks last", async () => {
    await show();

    fireEvent.click(screen.getByRole("button", { name: "Floor" }));
    expect(names()[0]).toBe("Sample Quarterback");
    expect(names().at(-1)).toBe("Made Up Runner");
    fireEvent.click(screen.getByRole("button", { name: /Floor/ }));
    expect(names().at(-1)).toBe("Made Up Runner");
    expect(screen.getByRole("columnheader", { name: "Floor" }).getAttribute("aria-sort")).toBe("ascending");
  });

  it("searches by player", async () => {
    await show();

    fireEvent.change(screen.getByRole("searchbox", { name: "Search NFL players" }), { target: { value: "zed" } });

    expect(names()).toEqual(["Zed Receiver"]);
  });

  it("shows one Showdown slate at a time, chosen by the user", async () => {
    await show();
    fireEvent.click(screen.getByRole("button", { name: "Showdown" }));
    const slate = screen.getByRole<HTMLSelectElement>("combobox");

    expect(Array.from(slate.options).map((option) => option.value)).toEqual(["BUF@MIA", "KC@DEN"]);
    expect(names()).toEqual(expect.arrayContaining(["Made Up Runner", "Other Slate Kicker"]));
    expect(names()).not.toContain("Zed Receiver");
    fireEvent.change(slate, { target: { value: "KC@DEN" } });
    expect(names()).toContain("Zed Receiver");
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual(
      ["Player", "Pos", "Team", "Salary", "Proj", "Pts/$1k", "Ceiling", "Total own", "CPT own", "CPT salary", "CPT proj"]);
  });

  it("lists Showdown rows with no slate under their own option, last", async () => {
    const unslated = { ...showdown, players: showdown.players.map((player, index) => (index === 0 ? { ...player, slate: null } : player)) };
    routes({ "/api/nfl/main": () => Response.json(main), "/api/nfl/showdown": () => Response.json(unslated) });
    await show();
    fireEvent.click(screen.getByRole("button", { name: "Showdown" }));
    const slate = screen.getByRole<HTMLSelectElement>("combobox");

    expect(Array.from(slate.options).map((option) => [option.value, option.textContent])).toEqual([["BUF@MIA", "BUF@MIA"], ["KC@DEN", "KC@DEN"], ["", "No slate"]]);
    fireEvent.change(slate, { target: { value: "" } });
    expect(names()).toEqual([unslated.players[0].player]);
    expect(screen.getByText("1 of 1 players")).toBeDefined();
  });

  it("keeps the position and team under a long player's name", async () => {
    await show();

    const cell = screen.getByText(/Featherstonehaugh/).closest("td")!;

    expect(cell.querySelector(".nfl-meta")!.textContent).toBe("WR · DEN · vs KC");
  });
});

describe("the NFL view without data", () => {
  it("says nothing is uploaded on the deployed site and never shows example data", async () => {
    vi.stubEnv("DEV", false);
    routes({ "/api/nfl/main": () => new Response("", { status: 404 }), "/api/nfl/showdown": () => new Response("", { status: 404 }) });

    await show();

    expect(screen.getByText("No NFL Main projections have been uploaded yet.")).toBeDefined();
    expect(screen.queryByText("Sample Quarterback")).toBeNull();
    expect(screen.queryByText(/Example data/)).toBeNull();
  });

  it("labels example data on the dev server", async () => {
    routes({ "/api/nfl/main": () => new Response("", { status: 404 }), "/api/nfl/showdown": () => new Response("", { status: 404 }) });

    await show();

    expect(screen.getByText(/^Example data\./)).toBeDefined();
    expect(screen.getByText("Sample Quarterback")).toBeDefined();
  });

  it("reports one source's failure without losing the other", async () => {
    routes({ "/api/nfl/main": () => new Response("", { status: 500 }), "/api/nfl/showdown": () => Response.json(showdown) });

    await show();
    expect(screen.getByRole("alert").textContent).toBe("Couldn't load the NFL projections.");
    fireEvent.click(screen.getByRole("button", { name: "Showdown" }));

    expect(screen.getByText("Made Up Runner")).toBeDefined();
  });

  it("loads a failed source again when the user retries", async () => {
    let answer = () => new Response("", { status: 500 });
    routes({ "/api/nfl/main": () => answer(), "/api/nfl/showdown": () => Response.json(showdown) });
    await show();
    expect(screen.getByRole("alert")).toBeDefined();

    answer = () => Response.json(main);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Retry" })); await new Promise((resolve) => setTimeout(resolve, 20)); });

    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Sample Quarterback")).toBeDefined();
  });
});
