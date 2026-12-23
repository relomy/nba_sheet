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
/** Each column's full name, which is also its accessible name at every width. */
const headings = () => screen.getAllByRole("columnheader").map((header) => header.querySelector("button")!.getAttribute("aria-label"));
const cellOf = (player: string, heading: string) => within(screen.getByText(player).closest("tr")!).getAllByRole("cell")[headings().indexOf(heading)];

describe("the NFL view with uploaded data", () => {
  beforeEach(() => routes({ "/api/nfl/main": () => Response.json(main), "/api/nfl/showdown": () => Response.json(showdown) }));

  it("shows the Main columns with ownership right after points per $1k, blanks as blank and zeros as zero", async () => {
    await show();

    expect(headings()).toEqual(["Player", "Pos", "Team", "Opp", "Salary", "Proj", "Pts/$1k", "Small own", "Large own", "Floor", "Ceiling"]);
    expect(cellOf("Made Up Runner", "Floor").textContent).toBe("");
    expect(cellOf("Made Up Runner", "Small own").textContent).toBe("");
    expect(cellOf("Zed Receiver", "Floor").textContent).toBe("0");
    expect(cellOf("Zed Receiver", "Small own").textContent).toBe("0%");
  });

  it("shows a salary in full and in thousands, one of the two at a time by CSS", async () => {
    await show();

    const salary = cellOf("Sample Quarterback", "Salary");
    expect(salary.querySelector(".money-full")!.textContent).toBe("$8,800");
    expect(salary.querySelector(".money-short")!.textContent).toBe("$8.8K");
  });

  it("keeps a blank salary blank and shows a zero salary as $0 in both forms", async () => {
    const edited = { ...main, players: main.players.map((player) => (
      player.player === "Made Up Runner" ? { ...player, salary: null } : player.player === "Zed Receiver" ? { ...player, salary: 0 } : player)) };
    routes({ "/api/nfl/main": () => Response.json(edited), "/api/nfl/showdown": () => Response.json(showdown) });
    await show();

    expect(cellOf("Made Up Runner", "Salary").textContent).toBe("");
    expect(cellOf("Made Up Runner", "Salary").querySelector(".money-short")).toBeNull();
    expect(cellOf("Zed Receiver", "Salary").querySelector(".money-full")!.textContent).toBe("$0");
    expect(cellOf("Zed Receiver", "Salary").querySelector(".money-short")!.textContent).toBe("$0");
  });

  it("gives the ownership headings full names, with shorter visible labels for phones", async () => {
    await show();

    expect(screen.getByRole("button", { name: "Small own" }).querySelector(".nfl-label-short")!.textContent).toBe("Sm own");
    expect(screen.getByRole("button", { name: "Large own" }).querySelector(".nfl-label-short")!.textContent).toBe("Lg own");
    expect(screen.getByRole("button", { name: "Floor" }).querySelector(".nfl-label-short")).toBeNull();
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
    expect(headings()).toEqual(
      ["Player", "Pos", "Team", "Salary", "Proj", "Pts/$1k", "Total own", "CPT own", "Ceiling", "CPT salary", "CPT proj"]);
    expect(screen.getByRole("button", { name: "Total own" }).querySelector(".nfl-label-short")!.textContent).toBe("Own");
    expect(screen.getByRole("button", { name: "CPT own" }).querySelector(".nfl-label-short")).toBeNull();
    const cptSalary = cellOf("Zed Receiver", "CPT salary");
    expect(cptSalary.querySelector(".money-full")!.textContent).toBe("$7,500");
    expect(cptSalary.querySelector(".money-short")!.textContent).toBe("$7.5K");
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
