// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { click, lineupNames, press, pressed, resetPage, SolvingWorker, startApp, tab } from "./nba-test-helpers";

beforeEach(resetPage);
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const exclude = async (name: string) => {
  await click(`Edit ${name}`);
  await click("Exclude");
};
const card = () => within(screen.getByRole("group", { name: "Changes" }));
const progress = () => screen.queryByRole("progressbar", { name: "Optimizing" });

describe("the bottom card", () => {
  it("shows a progress bar, Reset and Cancel while solving, with Mine as a skeleton", async () => {
    await startApp();
    await exclude("Cam Thomas");
    await click("Mine");
    expect(progress()).toBeNull();

    await click("Optimize");

    expect(progress()).not.toBeNull();
    expect(card().getByRole("button", { name: "Reset" })).toBeDefined();
    expect(card().getByRole("button", { name: "Cancel" })).toBeDefined();
    expect(await screen.findByText("Building your lineup…")).toBeDefined();
    expect(screen.queryByText("Make it yours")).toBeNull();
    expect(screen.queryByText("8 slots to fill")).toBeNull();
    const skeleton = [...document.querySelectorAll('[aria-hidden="true"] .lt-slot')].map((cell) => cell.textContent);
    expect(skeleton).toEqual(["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]);

    SolvingWorker.last!.finish();

    expect(progress()).toBeNull();
    expect(lineupNames("Mine")).toHaveLength(8);
    expect(screen.queryByText("Building your lineup…")).toBeNull();
  });

  it("keeps Mine on screen while solving it again", async () => {
    await startApp();
    await exclude("Cam Thomas");
    await click("Optimize");
    SolvingWorker.last!.finish();
    await exclude(lineupNames("Mine")[0]);

    await click("Optimize");

    expect(lineupNames("Mine")).toHaveLength(8);
    expect(screen.queryByText("Building your lineup…")).toBeNull();
  });

  it("offers Reset while solving even with nothing changed", async () => {
    await startApp();

    await press("Enter", { metaKey: true });
    await click("Reset");

    expect(SolvingWorker.last!.terminated).toBe(true);
    expect(screen.queryByRole("group", { name: "Changes" })).toBeNull();
  });

  it("goes back to the tab and page it was solving from when reset before there is a Mine", async () => {
    await startApp();
    await tab("Players");
    await exclude("Cam Thomas");
    await click("Optimize");

    await click("Reset");

    expect(SolvingWorker.last!.terminated).toBe(true);
    expect(pressed("NBA view")).toBe("Players");
    expect(document.activeElement).toBe(within(screen.getByRole("group", { name: "NBA view" })).getByRole("button", { name: "Players" }));
    await tab("Lineup");
    expect(pressed("Lineup shown")).toBe("Built-in");
  });

  it("holds a failure in the card with its row, announced", async () => {
    await startApp();
    await tab("Players");
    await exclude("Cam Thomas");
    await click("Optimize");
    SolvingWorker.last!.onerror?.({ message: "boom" } as ErrorEvent);
    const alert = await screen.findByRole("alert");

    expect(screen.getByRole("group", { name: "Changes" }).parentElement!.contains(alert)).toBe(true);
    expect(alert.querySelector("svg")).not.toBeNull();
  });
});
