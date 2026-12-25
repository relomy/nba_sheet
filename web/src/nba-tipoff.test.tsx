import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { onPhone, resetPage, startApp, tab } from "./nba-test-helpers";
import { spansDays, tipoffText } from "./nba";
import { parseSnapshot } from "./snapshot";

beforeEach(resetPage);
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const secondLine = (table: string, name: string) => within(screen.getByRole("table", { name })).getByRole("button", { name: `Edit ${table}` }).closest("tr")!.querySelector("small")!.textContent;
const TIP = "2000-01-01T00:30:00Z"; // 7:30 PM ET on Dec 31

describe("tipoffText", () => {
  it("formats a normal time in ET, long or short, naming the day only when asked", () => {
    expect(tipoffText(TIP, { days: false, short: false })).toBe("7:30 PM");
    expect(tipoffText(TIP, { days: false, short: true })).toBe("7:30p");
    expect(tipoffText(TIP, { days: true, short: false })).toBe("Fri 7:30 PM");
    expect(tipoffText("2026-07-01T23:00:00Z", { days: false, short: true })).toBe("7:00p");
  });
  it("is empty for a missing time", () => expect(tipoffText(undefined, { days: true, short: false })).toBe(""));
  it("sees a slate spanning two ET dates, not two UTC dates", () => {
    const player = (tipoff?: string) => ({ tipoff }) as never;
    expect(spansDays([player("2000-01-01T00:30:00Z"), player("2000-01-01T03:00:00Z"), player()])).toBe(false);
    expect(spansDays([player("2000-01-01T00:30:00Z"), player("2000-01-01T17:00:00Z")])).toBe(true);
  });
});

describe("the snapshot's tip-off", () => {
  const snapshot = () => structuredClone(example) as typeof example & { players: { tipoff?: string }[] };
  it("keeps a tip-off, and loads an older snapshot without one", () => {
    expect(parseSnapshot(snapshot()).players.find((player) => player.id === "p1")!.tipoff).toBe("2000-01-01T02:00:00Z");
    const old = snapshot();
    old.players.forEach((player) => delete player.tipoff);
    expect(parseSnapshot(old).players.every((player) => !("tipoff" in player))).toBe(true);
  });
  it("rejects a tip-off that is not a timestamp", () => {
    const bad = snapshot();
    bad.players[0].tipoff = "tonight";
    expect(() => parseSnapshot(bad)).toThrow(/tip-off/);
  });
});

describe("tip-off times on the NBA rows", () => {
  const withTip = (name: string, tipoff?: string) => {
    const copy = structuredClone(example) as typeof example & { players: { name: string; tipoff?: string }[] };
    const player = copy.players.find((entry) => entry.name === name)!;
    if (tipoff) player.tipoff = tipoff; else delete player.tipoff;
    return copy;
  };

  it("shows the time after the team on both tabs", async () => {
    const reaves = example.players.find((player) => player.name === "Austin Reaves")!;
    await startApp(withTip("Austin Reaves", TIP));
    expect(secondLine("Austin Reaves", "Built-in lineup")).toBe(`SG/PG ${reaves.team} · 7:30 PM 5/5`);
    await tab("Players");
    expect(secondLine("Austin Reaves", "Players")).toBe(`SG/PG ${reaves.team} · 7:30 PM`);
  });

  it("shows no time or separator for a player without a tip-off", async () => {
    await startApp(withTip("Austin Reaves"));
    expect(secondLine("Austin Reaves", "Built-in lineup")).not.toContain("·");
  });

  it("names the day on every row when the slate spans two ET dates", async () => {
    await startApp(withTip("Austin Reaves", "2000-01-02T00:30:00Z"));
    expect(secondLine("Austin Reaves", "Built-in lineup")).toContain("· Sat 7:30 PM");
    expect(secondLine("Cam Thomas", "Built-in lineup")).toMatch(/· Fri 7:00 PM 4\/5$/);
  });

  it("uses the short form on a phone, before the top-lineups badge", async () => {
    onPhone();
    await startApp(withTip("Austin Reaves", TIP));
    expect(secondLine("Austin Reaves", "Built-in lineup")).toContain("· 7:30p");
    await tab("Players");
    expect(secondLine("Austin Reaves", "Players")).toContain("· 7:30p");
  });
});

const withTipOnly = (name: string, tipoff: string) => {
  const copy = structuredClone(example) as typeof example & { players: { name: string; tipoff?: string }[] };
  copy.players.find((entry) => entry.name === name)!.tipoff = tipoff;
  return copy;
};

describe("a second line that does not fit", () => {
  it("keeps the tip-off in one piece and lets the line wrap before the badge", async () => {
    await startApp(withTipOnly("Austin Reaves", TIP));
    await tab("Players");
    const small = within(screen.getByRole("table", { name: "Players" })).getByRole("button", { name: "Edit Austin Reaves" }).closest("tr")!.querySelector("small")!;
    expect(small.classList.contains("nba-sub")).toBe(true);
    expect(small.querySelector(".nba-tip")!.textContent).toBe(" · 7:30 PM");
  });

  it("does the same on the lineup, where an Excluded tag can take the badge's place", async () => {
    await startApp(withTipOnly("Austin Reaves", TIP));
    const small = within(screen.getByRole("table", { name: "Built-in lineup" })).getByRole("button", { name: "Edit Austin Reaves" }).closest("tr")!.querySelector("small")!;
    expect(small.classList.contains("nba-sub")).toBe(true);
    expect(small.querySelector(".nba-tip")!.textContent).toBe(" · 7:30 PM");
  });
});
