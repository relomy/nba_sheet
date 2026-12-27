import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { click, lineupNames, onWide, pressed, resetPage, SolvingWorker, startApp, tab } from "./nba-test-helpers";

beforeEach(() => { resetPage(); vi.spyOn(console, "error").mockImplementation(() => {}); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const locked = async () => {
  await startApp();
  await tab("Players");
  await click("Edit Austin Reaves");
  await click("Lock");
};
const fail = () => act(async () => { SolvingWorker.last!.onerror?.({ message: "boom" } as ErrorEvent); });
const skeleton = () => document.querySelector(".lt.sk");

describe("pressing Optimize", () => {
  it("shows Mine's slots at once, and greys in the rows only when the solve is slow", async () => {
    await locked();
    vi.useFakeTimers();

    await click("Optimize");

    expect(pressed("NBA view")).toBe("Lineup");
    expect(pressed("Lineup shown")).toBe("Mine");
    expect([...skeleton()!.querySelectorAll(".lt-slot")].map((cell) => cell.textContent)).toEqual(["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]);
    expect(skeleton()!.classList.contains("sk-held")).toBe(true);
    expect(screen.queryByText("Building your lineup…")).toBeNull();
    expect(screen.queryByText("Make it yours")).toBeNull();
    await act(async () => { vi.advanceTimersByTime(300); });
    expect(skeleton()!.classList.contains("sk-held")).toBe(false);
    expect(screen.getByText("Building your lineup…")).toBeDefined();
  });

  it("keeps Mine's lineup on screen while solving it again", async () => {
    await locked();
    await click("Optimize");
    SolvingWorker.last!.finish();
    const mine = lineupNames("Mine");
    await click("Edit Austin Reaves");
    await click("Exclude");
    await click("Built-in");

    await click("Optimize");

    expect(pressed("Lineup shown")).toBe("Mine");
    expect(lineupNames("Mine")).toEqual(mine);
  });

  it("goes back to where you were when you cancel with no Mine", async () => {
    await locked();
    await click("Optimize");
    await click("Cancel");

    expect(pressed("NBA view")).toBe("Players");
    await tab("Lineup");
    expect(pressed("Lineup shown")).toBe("Built-in");
  });

  it("goes back when an edit cancels the solve with no Mine", async () => {
    onWide();
    await startApp();
    const edit = () => act(async () => { fireEvent.click(within(screen.getByRole("table", { name: "Players" })).getByRole("button", { name: "Edit Austin Reaves" })); });
    await edit();
    await click("Lock");
    await click("Optimize");

    await edit();
    await click("Locked");

    expect(SolvingWorker.last!.terminated).toBe(true);
    expect(pressed("Lineup shown")).toBe("Built-in");
  });

  it("goes back when the solve fails with no Mine", async () => {
    await locked();
    await click("Optimize");
    await fail();

    expect(pressed("NBA view")).toBe("Players");
    expect(screen.getByRole("alert").textContent).toBe("The optimizer stopped unexpectedly. Try again.");
  });

  it("stays where you went while it was solving", async () => {
    await locked();
    await click("Optimize");
    await click("Built-in");
    await fail();

    expect(pressed("NBA view")).toBe("Lineup");
    expect(pressed("Lineup shown")).toBe("Built-in");
  });

  it("puts Built-in back beside the players after a cancel", async () => {
    onWide();
    await startApp();
    await act(async () => { fireEvent.click(within(screen.getByRole("table", { name: "Players" })).getByRole("button", { name: "Edit Austin Reaves" })); });
    await click("Lock");
    await click("Optimize");
    expect(pressed("Lineup shown")).toBe("Mine");

    await click("Cancel");

    expect(pressed("Lineup shown")).toBe("Built-in");
  });
});
