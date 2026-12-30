import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import example from "../fixtures/synthetic-example-snapshot.json";
import { changeBar, click, emptyMine, lineupNames, lineupTab, onPhone, onWide, playerNames, points, press, pressed, projection, resetPage, SolvingWorker, startApp, tab, type } from "./nba-test-helpers";

beforeEach(resetPage);
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const BUILT_IN = ["Austin Reaves", "Cam Thomas", "OG Anunoby", "Naz Reid", "Daniel Gafford", "Coby White", "Jabari Smith Jr.", "Walker Kessler"];
const optimize = async () => { await click("Optimize"); SolvingWorker.last!.finish(); };
const importFile = async (value: unknown) => {
  const file = { text: async () => JSON.stringify(value) };
  await act(async () => { fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } }); });
};

describe("the NBA lineup flow", () => {
  it("opens on the built-in lineup with its published points and no change bar", async () => {
    await startApp();

    expect(pressed("NBA view")).toBe("Lineup");
    expect(pressed("Lineup shown")).toBe("Built-in");
    expect(lineupNames("Built-in")).toEqual(BUILT_IN);
    expect(points()).toBe("254.3");
    expect(changeBar()).toBe("");
    expect(screen.getByText("Example data")).toBeDefined();
    await click("Mine");
    expect(emptyMine()).not.toBeNull();
    await click("Choose players");
    expect(pressed("NBA view")).toBe("Players");
  });

  it("counts edits, locks and exclusions, optimizes, compares, and resets", async () => {
    await startApp();
    await tab("Players");
    await click("Edit Nikola Jokic");
    await click("Raise projection to the next half point");
    await click("Edit Derrick White");
    await click("Lock");
    await click("Edit Austin Reaves");
    await click("Exclude");

    expect(changeBar()).toContain("3 changes");
    await optimize();

    expect(pressed("NBA view")).toBe("Lineup");
    expect(pressed("Lineup shown")).toBe("Mine");
    expect(changeBar()).toBe("");
    const mine = lineupNames("Mine");
    expect(mine).toContain("Derrick White");
    expect(mine).not.toContain("Austin Reaves");
    expect(screen.getByText(/Mine is [\d.]+ points (higher|lower), using your projections\.$/)).toBeDefined();
    expect(lineupTab("Mine")).toMatch(/^Mine[\d.]+[+−][\d.]+$/);
    expect(screen.getByText("Out:").closest("p")!.textContent).toContain("A. Reaves");
    const fresh = mine.filter((name) => !BUILT_IN.includes(name));
    expect(screen.getAllByText("New", { selector: "em" })).toHaveLength(fresh.length);

    // Built-in keeps its players, and now scores with the user's projections.
    await click("Built-in");
    expect(lineupNames("Built-in")).toEqual(BUILT_IN);

    await click("Edit Cam Thomas");
    await click("Exclude");
    expect(changeBar()).toContain("1 new change");
    await click("Reset");

    expect(changeBar()).toBe("");
    expect(points()).toBe("254.3");
    await click("Mine");
    expect(emptyMine()).not.toBeNull();
  });

  it("says when every change has been undone, offering only Reset", async () => {
    await startApp();
    await click("Edit Cam Thomas");
    await click("Exclude");
    await optimize();
    await tab("Players");
    await click("Edit Cam Thomas");
    await click("Undo changes");

    expect(changeBar()).toContain("All changes undone");
    expect(screen.queryByRole("button", { name: "Optimize" })).toBeNull();
    await tab("Lineup");
    await click("Reset");
    expect(changeBar()).toBe("");
  });

  it("keeps an excluded built-in player in Built-in, marked, and lists them as out of Mine", async () => {
    await startApp();
    await click("Edit Austin Reaves");
    await click("Exclude");

    expect(lineupNames("Built-in")).toEqual(BUILT_IN);
    const row = screen.getByRole("button", { name: "Edit Austin Reaves" }).closest("tr")!;
    expect(within(row).getByRole("img", { name: "Excluded" })).toBeDefined();
    expect(points()).toBe("254.3");

    await optimize();

    expect(lineupNames("Mine")).not.toContain("Austin Reaves");
    expect(screen.getByText(/Mine is [\d.]+ points lower\.$/)).toBeDefined();
  });

  it("explains when no legal lineup fits, until something changes", async () => {
    await startApp();
    await tab("Players");
    for (const name of ["Nikola Jokic", "Jayson Tatum", "Domantas Sabonis", "Jalen Brunson", "Donovan Mitchell", "Tyrese Maxey"]) {
      await click(`Edit ${name}`);
      await click("Lock");
    }
    await optimize();

    expect(screen.getByRole("alert").textContent).toBe("These locks and exclusions leave no legal eight-player lineup under the $50,000 cap.");
    expect(pressed("NBA view")).toBe("Players");
    await click("Edit Tyrese Maxey");
    await click("Locked");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("can be cancelled while solving, and starts and cancels from the keyboard", async () => {
    await startApp();
    await press("Enter", { metaKey: true });
    const first = SolvingWorker.last!;
    expect(changeBar()).toContain("Optimizing…");
    await click("Cancel");
    expect(first.terminated).toBe(true);
    expect(changeBar()).toBe("");

    await press("Enter", { ctrlKey: true });
    await press("Enter", { ctrlKey: true });
    expect(SolvingWorker.last!.terminated).toBe(true);
    expect(changeBar()).toBe("");
  });

  it("reports a solver that stops", async () => {
    await startApp();
    await press("Enter", { metaKey: true });
    await act(async () => { SolvingWorker.last!.onerror?.({ message: "boom" } as ErrorEvent); });

    expect(screen.getByRole("alert").textContent).toBe("The optimizer stopped unexpectedly. Try again.");
  });
});

describe("a solve that finishes late", () => {
  const solvedMine = async () => {
    await startApp();
    await click("Edit Austin Reaves");
    await click("Exclude");
    await optimize();
    return lineupNames("Mine");
  };

  it("is dropped when the pool was edited meanwhile", async () => {
    const before = await solvedMine();
    await click("Edit Cam Thomas");
    await click("Exclude");
    await click("Optimize");
    const stale = SolvingWorker.last!;
    // Optimize showed Mine; the edit is made back among the players.
    await tab("Players");
    await click("Edit Cam Thomas");
    await click("Excluded");
    stale.finish();

    await tab("Lineup");
    expect(lineupNames("Mine")).toEqual(before);
  });

  it("is dropped when a snapshot was imported meanwhile", async () => {
    await solvedMine();
    await press("Enter", { metaKey: true });
    const stale = SolvingWorker.last!;
    await importFile({ ...example, snapshotId: "saved-other" });
    stale.finish();
    await click("Mine");

    expect(emptyMine()).not.toBeNull();
  });

  it("does not scroll the NFL page", async () => {
    await startApp();
    await press("Enter", { metaKey: true });
    // Held before the switch: NFL starts a solve of its own, which would become `last`.
    const nba = SolvingWorker.last!;
    await click("NFL");
    const scrolled = vi.spyOn(document.documentElement, "scrollTop", "set");
    nba.finish();

    expect(scrolled).not.toHaveBeenCalled();
    await click("NBA");
    expect(pressed("Lineup shown")).toBe("Mine");
  });
});

/** Everything the page's status regions say, the data warnings among them. */
const statusText = () => screen.queryAllByRole("status").map((status) => status.textContent).join("");

describe("importing a snapshot", () => {
  it("goes to the top and says what arrived", async () => {
    await startApp();
    const scrolled = vi.spyOn(document.documentElement, "scrollTop", "set");
    await importFile({ ...example, snapshotId: "saved-other", slate: { ...example.slate, name: "Friday slate" } });

    expect(scrolled).toHaveBeenCalledWith(0);
    expect(screen.getByText("Imported Friday slate.").getAttribute("role")).toBe("status");
  });
});

describe("what a screen reader hears", () => {
  it("names a row's lock, exclusion and newness", async () => {
    await startApp();
    const described = (name: string) => {
      const button = screen.getByRole("button", { name: `Edit ${name}` });
      return button.getAttribute("aria-description") ?? document.getElementById(button.getAttribute("aria-describedby")!)!.textContent!;
    };
    await click("Edit Cam Thomas");
    await click("Lock");
    await click("Edit Austin Reaves");
    await click("Exclude");

    expect(described("Cam Thomas")).toContain("Locked");
    expect(described("Austin Reaves")).toContain("Excluded");
    await optimize();
    const added = lineupNames("Mine").find((name) => !BUILT_IN.includes(name))!;
    expect(described(added)).toContain("New");
    await tab("Players");
    expect(described("Cam Thomas")).toBe("Locked, In your lineup");
    expect(described("Austin Reaves")).toBe("Excluded");
  });

  it("shows an edited projection's source value unrounded", async () => {
    await startApp({ ...example, snapshotId: "saved-precise", recommendation: { ...example.recommendation, points: example.recommendation.points + 0.04 },
      players: example.players.map((player) => (player.name === "OG Anunoby" ? { ...player, projection: 32.64 } : player)) });
    await click("Edit OG Anunoby");
    await type(projection("OG Anunoby"), "32.6");

    expect(screen.getByText("was 32.64")).toBeDefined();
  });
});

describe("editing a projection", () => {
  const open = async () => { await startApp(); await click("Edit OG Anunoby"); };

  it("steps to the next half point either way", async () => {
    await open();
    await type(projection("OG Anunoby"), "32.7");
    await click("Raise projection to the next half point");
    expect(projection("OG Anunoby").value).toBe("33.0");
    await click("Raise projection to the next half point");
    expect(projection("OG Anunoby").value).toBe("33.5");
    await type(projection("OG Anunoby"), "32.7");
    await click("Lower projection to the next half point");
    expect(projection("OG Anunoby").value).toBe("32.5");
  });

  it("accepts an exact typed value, scores Built-in with it, and counts going back as no change", async () => {
    await open();
    await type(projection("OG Anunoby"), "42.75");

    expect(projection("OG Anunoby").value).toBe("42.75");
    expect(points()).toBe("264.4");
    expect(screen.getByText("was 32.6")).toBeDefined();
    await type(projection("OG Anunoby"), "32.6");
    expect(changeBar()).toBe("");
  });

  it("does not re-sort rows during an edit", async () => {
    await startApp();
    await tab("Players");
    const before = playerNames();
    await click("Edit OG Anunoby");
    await type(projection("OG Anunoby"), "99");

    expect(playerNames()).toEqual(before);
    await tab("Lineup");
    await tab("Players");
    expect(playerNames()[0]).toBe("OG Anunoby");
  });

  it("re-sorts rows on a reset", async () => {
    await startApp();
    await tab("Players");
    const before = playerNames();
    await click("Edit OG Anunoby");
    await type(projection("OG Anunoby"), "99");
    await tab("Lineup");
    await tab("Players");

    await click("Reset");

    expect(playerNames()).toEqual(before);
  });
});

describe("the Players tab", () => {
  it("searches name, team and position, reached with / from the lineup", async () => {
    await startApp();
    await press("/");
    const search = screen.getByRole("searchbox", { name: "Search players" });
    expect(document.activeElement).toBe(search);

    await type(search, "jokic");
    expect(playerNames()).toEqual(["Nikola Jokic"]);
    await type(search, "uta");
    expect(playerNames()).toEqual(["Walker Kessler"]);
    await type(search, "pf");
    expect(playerNames()).toContain("Paolo Banchero");
    await type(search, "zzz");
    await click("Clear search and filters");
    expect(playerNames()).toHaveLength(28);
  });

  it("marks the lineup being viewed and each player's top lineups", async () => {
    await startApp();
    await tab("Players");
    const row = () => screen.getByRole("button", { name: "Edit Austin Reaves" }).closest("tr")!;

    expect(within(row()).getByText("In built-in lineup")).toBeDefined();
    expect(within(row()).getByRole("img", { name: "In 5 of the pipeline's top 5 lineups" }).textContent).toBe("5/5");
  });

  it("sorts every desktop column both ways, names first ascending", async () => {
    onWide();
    await startApp();
    await click("Player");
    expect(playerNames()[0]).toBe("Austin Reaves");
    await click("Salary");
    expect(playerNames()[0]).toBe("Nikola Jokic");
    await click("Salary");
    expect(playerNames()[0]).toBe("Brook Lopez");
    for (const name of ["Position", "Points per $1K", "Projection", "Minutes", "Ownership", "Top lineups"]) expect(screen.getByRole("button", { name })).toBeDefined();
  });

  it("offers a sort list on a phone", async () => {
    onPhone();
    await startApp();
    await tab("Players");

    await type(screen.getByRole("combobox", { name: "Sort" }), "salary");

    expect(playerNames()[0]).toBe("Nikola Jokic");
    expect(screen.queryByRole("button", { name: "Team" })).toBeNull();
  });

  it("leaves out badges, ownership and minutes a snapshot does not have", async () => {
    const bare = { ...example, snapshotId: "saved-bare", topLineups: undefined, players: example.players.map(({ ownership: _ownership, ...player }) => ({ ...player, minutes: 0 })) };
    await startApp(bare);
    const absent = () => {
      expect(screen.queryByText(/of the top/)).toBeNull();
      expect(screen.queryByRole("img", { name: /top/ })).toBeNull();
      expect(screen.queryByRole("columnheader", { name: /Own/ })).toBeNull();
      expect(document.querySelector("tbody")!.textContent).not.toContain("min");
    };

    absent();
    await tab("Players");
    absent();
    expect(screen.queryByRole("button", { name: "Minutes" })).toBeNull();
  });
});

describe("remembering and saving", () => {
  it("remembers the opening tab chosen in slate details", async () => {
    await startApp();
    const choice = screen.getByRole("group", { name: "Open NBA on" });
    await act(async () => { within(choice).getByRole("button", { name: "Players", hidden: true }).click(); });
    expect(screen.getByText("Next time, NBA opens on Players.")).toBeDefined();
    cleanup();
    vi.resetModules();
    document.body.innerHTML = '<div id="root"></div>';

    await startApp();

    expect(pressed("NBA view")).toBe("Players");
  });

  it("restores edits after a reload, reopens on Built-in, and drops Mine with its snapshot", async () => {
    await startApp();
    await click("Edit Austin Reaves");
    await click("Exclude");
    await optimize();
    cleanup();
    vi.resetModules();
    document.body.innerHTML = '<div id="root"></div>';

    await startApp();

    expect(pressed("Lineup shown")).toBe("Built-in");
    expect(changeBar()).toContain("1 change");
    await optimize();
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    const file = { text: async () => JSON.stringify({ ...example, snapshotId: "saved-other" }) };
    await act(async () => { fireEvent.change(input, { target: { files: [file] } }); });
    expect(pressed("Lineup shown")).toBe("Built-in");
    expect(changeBar()).toBe("");
  });

  it("survives a re-import that reuses the version with a different pool", async () => {
    await startApp();
    await press("Enter", { metaKey: true });
    SolvingWorker.last!.finish();
    await tab("Players");
    const ids = new Set(example.recommendation.picks.map((pick) => pick.playerId));
    const renamed = (id: string) => (ids.has(id) ? id : `${id}-new`);
    const swapped = { ...example, topLineups: undefined, players: example.players.map((player) => ({ ...player, id: renamed(player.id) })) };
    const file = { text: async () => JSON.stringify(swapped) };
    await act(async () => { fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } }); });

    expect(playerNames()).toHaveLength(28);
  });

  it("copies and exports the lineup being viewed", async () => {
    const writeText = vi.fn(async (_text: string) => {});
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const blobs: Blob[] = [];
    URL.createObjectURL = vi.fn((blob: Blob) => { blobs.push(blob); return "blob:x"; });
    URL.revokeObjectURL = vi.fn();
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
    await startApp();

    await click("Copy");
    await click("Export CSV");

    expect(writeText.mock.calls[0][0].split("\n")[1]).toBe("PG\tAustin Reaves\tLAL\tSG/PG\t$7,000\t36.2");
    expect(screen.getByText("Copied the built-in lineup.")).toBeDefined();
    expect(names).toEqual(["recommended-lineup.csv"]);
    expect((await blobs[0].text()).split("\n")[1]).toBe('"PG","Austin Reaves","LAL","SG/PG","7000","36.2"');
    writeText.mockRejectedValueOnce(new Error("denied"));
    await click(/^Cop(y|ied)$/);
    expect(screen.getByText("Clipboard access was blocked. Use Export CSV to save the lineup.")).toBeDefined();
  });

  it("names the CSV button in full, though a phone shows only CSV", async () => {
    onPhone();
    await startApp();

    expect(screen.getByRole("button", { name: "Export CSV" }).lastChild!.textContent).toBe("CSV");
  });

  it.each([
    [2, "2h ago", null],
    [49, "2d ago", "This data is over a day old. Check the slate before you use it."],
    [-2, "age unknown", "The data's time is ahead of this device's clock, so its age can't be worked out."],
  ])("labels a source updated %i hours ago", async (hours, label, warning) => {
    const updatedAt = new Date(Date.now() - hours * 3_600_000 - 60_000 * Math.sign(hours)).toISOString();
    await startApp({ ...example, snapshotId: "saved-aged", source: { ...example.source, updatedAt } });

    expect(screen.getByRole("button", { name: /^(ETR|updated) / }).textContent).toContain(label);
    expect(screen.queryByText("Example data")).toBeNull();
    if (warning) expect(screen.getByText(warning, { selector: '[role="status"]' })).toBeDefined();
    else expect(statusText()).toBe("");
  });

  it("says nothing alarming about data several hours old", async () => {
    const updatedAt = new Date(Date.now() - 20 * 3_600_000).toISOString();
    await startApp({ ...example, snapshotId: "saved-aging", source: { ...example.source, updatedAt } });

    const line = screen.getByRole("button", { name: /^(ETR|updated) / });
    expect(line.textContent).toContain("20h ago");
    expect(line.getAttribute("data-state")).toBe("unknown");
    expect(statusText()).toBe("");
  });
});
