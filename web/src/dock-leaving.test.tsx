import { act, cleanup, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { click, resetPage, startApp, tab } from "./nba-test-helpers";

beforeEach(resetPage);
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const motion = (reduced: boolean) => vi.stubGlobal("matchMedia", (query: string) => ({
  matches: reduced && query === "(prefers-reduced-motion: reduce)", addEventListener: () => {}, removeEventListener: () => {},
}));
const leaving = () => document.querySelector<HTMLElement>(".dock-leaving");
const card = async () => {
  await startApp();
  await tab("Players");
  await click("Edit Cam Thomas");
  await click("Lock");
};

describe("the bottom card leaving", () => {
  it("slides a copy out, which nobody can reach, while the card itself is already empty", async () => {
    motion(false);
    await card();
    expect(leaving()).toBeNull();

    await click("Reset");

    expect(leaving()!.textContent).toContain("1 change");
    expect(leaving()!.hasAttribute("inert")).toBe(true);
    expect(leaving()!.getAttribute("aria-hidden")).toBe("true");
    expect(screen.queryByRole("group", { name: "Changes" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Optimize" })).toBeNull();
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 500)); });
    expect(leaving()).toBeNull();
  });

  it("drops the copy at once when the card is needed again", async () => {
    motion(false);
    await card();
    await click("Reset");

    await click("Lock");

    expect(leaving()).toBeNull();
    expect(screen.getByRole("group", { name: "Changes" })).toBeDefined();
  });

  it("goes at once with reduced motion", async () => {
    motion(true);
    await card();

    await click("Reset");

    expect(leaving()).toBeNull();
  });
});
