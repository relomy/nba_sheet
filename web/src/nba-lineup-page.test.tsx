import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { click, lineupTab, resetPage, SolvingWorker, startApp } from "./nba-test-helpers";

beforeEach(resetPage);
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const optimize = async () => { await click("Optimize"); SolvingWorker.last!.finish(); };
const importFile = async (value: unknown) => {
  const file = { text: async () => JSON.stringify(value) };
  await act(async () => { fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } }); });
};

describe("the lineup page's tabs, panel and slate details", () => {
  const fact = (term: string) => screen.queryByText(term, { selector: "dt" })?.nextElementSibling?.textContent ?? null;

  it("tags an imported snapshot after the contest type and names its slate in Slate details", async () => {
    await startApp();
    expect(screen.queryByText("Imported", { selector: "span" })).toBeNull();
    expect(fact("Slate name")).toBeNull();

    await importFile({ ...example, snapshotId: "saved-other", slate: { ...example.slate, name: "Friday slate" } });

    expect(screen.getByText("Imported", { selector: "span" }).previousElementSibling!.textContent).toBe(example.slate.contestType);
    expect(fact("Slate name")).toBe("Friday slate");
  });

  it("carries both totals on the tabs, scored with the user's edits, before and after Mine is built", async () => {
    await startApp();
    expect(lineupTab("Built-in")).toBe("Built-in254.3");
    expect(lineupTab("Mine")).toBe("Minenot built yet");

    await click("Edit Austin Reaves");
    await click("Lock");
    await optimize();

    expect(lineupTab("Built-in")).toBe("Built-in254.3");
    expect(lineupTab("Mine")).toBe("Mine254.3level");
    expect(screen.getByText("Same players as Built-in")).toBeDefined();
  });

  it("confirms a copy on the button", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: async () => {} } });
    await startApp();

    await click("Copy");

    expect(screen.getByRole("button", { name: "Copied" })).toBeDefined();
  });

  it("does not carry Copied over to the other lineup", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: async () => {} } });
    await startApp();
    await click("Edit Austin Reaves");
    await click("Lock");
    await optimize();
    await click("Copy");

    await click("Built-in");

    expect(screen.queryByRole("button", { name: "Copied" })).toBeNull();
    expect(screen.getByRole("button", { name: "Copy" })).toBeDefined();
  });
});
