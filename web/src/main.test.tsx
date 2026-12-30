import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import etrGoldenSnapshot from "../fixtures/etr-golden-snapshot.json";
import { SolvingWorker } from "./nba-test-helpers";

const EXAMPLE = "Example data";
// The golden snapshot's metric, which the example does not share.
const PUBLISHED = etrGoldenSnapshot.metric;
const LOADING = "Loading the latest lineup…";
const UNPUBLISHED = "No lineup yet";
const FAILED = "Couldn't load the lineup";
const REJECTED = "That file isn't a valid snapshot. Your lineup hasn't changed.";

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  vi.spyOn(console, "error");
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  document.body.innerHTML = '<div id="root"></div>';
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

/** Starts the app with `/api/snapshot` left pending until the test answers it, each time it is asked. */
async function startApp() {
  let resolve!: (response: Response) => void;
  vi.stubGlobal("fetch", vi.fn((url: string) => (url === "/api/etr-status"
    ? Promise.resolve(new Response("", { status: 404 }))
    : new Promise<Response>((done) => { resolve = done; }))));
  await act(async () => { await import("./main"); });
  return (response: Response) => act(async () => {
    resolve(response);
    // Let the body be read and parsed before asserting.
    await new Promise((done) => setTimeout(done, 20));
  });
}

const tab = (name: string) => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NBA view" })).getByRole("button", { name })); });
const click = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const button = (name: string | RegExp) => screen.queryByRole("button", { name });
const published = () => Response.json(etrGoldenSnapshot);
const unpublished = () => new Response("Not Found", { status: 404 });
const failed = () => new Response("Forbidden", { status: 403 });

async function importSnapshot(value: unknown) {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  const file = { text: async () => JSON.stringify(value) };
  await act(async () => { fireEvent.change(input, { target: { files: [file] } }); });
}

describe("while the published snapshot is loading", () => {
  it("shows the title and tabs but no lineup, players or actions", async () => {
    await startApp();

    for (const name of ["Lineup", "Players"]) {
      await tab(name);
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("NBANFL");
      expect(screen.queryByText(EXAMPLE)).toBeNull();
      expect(screen.queryByRole("table")).toBeNull();
      expect(screen.queryByRole("searchbox")).toBeNull();
      expect(button(/^(Edit|Copy|Export|Import|Optimize)/)).toBeNull();
    }
    await act(async () => { fireEvent.keyDown(document.body, { key: "Enter", ctrlKey: true }); });
    expect(screen.queryByRole("group", { name: "Changes" })).toBeNull();
  });

  it("says it is loading only after 300 ms", async () => {
    vi.useFakeTimers();
    await startApp();

    await act(async () => { vi.advanceTimersByTime(299); });
    expect(screen.queryByText(LOADING)).toBeNull();
    await act(async () => { vi.advanceTimersByTime(1); });
    expect(screen.getByText(LOADING).getAttribute("role")).toBe("status");
  });

  it("draws the page that is coming, held back as long, with nothing to act on", async () => {
    vi.useFakeTimers();
    await startApp();
    const slots = () => [...document.querySelectorAll(".lt.sk .lt-slot")].map((cell) => cell.textContent);
    expect(slots()).toEqual([]);

    await act(async () => { vi.advanceTimersByTime(300); });

    expect(slots()).toEqual(["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]);
    expect(document.querySelectorAll(".sk-chart circle").length).toBeGreaterThan(0);
    expect(screen.queryByRole("table")).toBeNull();
    expect(button(/^(Built-in|Mine|Copy)/)).toBeNull();
    await tab("Players");
    expect(document.querySelectorAll(".lt.sk .lt-row")).toHaveLength(9);
  });

  it("still switches to NFL", async () => {
    await startApp();

    await click("NFL");

    expect(button("NFL")!.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("group", { name: "NFL view" })).toBeDefined();
  });
});

describe("once the request ends", () => {
  it("shows the published snapshot with its saved edits, on the chosen opening tab", async () => {
    localStorage.setItem("nba-open-tab", "players");
    let answer = await startApp();
    await answer(published());
    await click("Edit Nikola Jokic");
    await click("Exclude");
    cleanup();
    vi.resetModules();
    document.body.innerHTML = '<div id="root"></div>';

    answer = await startApp();
    await answer(published());

    expect(screen.getByRole("searchbox", { name: "Search players" })).toBeDefined();
    expect(screen.getByRole("group", { name: "Changes" }).textContent).toContain("1 change");
    await tab("Lineup");
    expect(screen.getByText(PUBLISHED)).toBeDefined();
    expect(screen.queryByText(EXAMPLE)).toBeNull();
  });

  it("shows no example in a deployed build with nothing published, until asked", async () => {
    vi.stubEnv("DEV", false);
    const answer = await startApp();

    await answer(unpublished());

    expect(screen.getByText(UNPUBLISHED)).toBeDefined();
    expect(screen.queryByText(EXAMPLE)).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(button("Try again")).toBeNull();
    expect(button("Import snapshot")).toBeDefined();
    await click("Show example data");
    expect(screen.getByText(EXAMPLE)).toBeDefined();
  });

  it("shows the labelled example on the dev server with nothing published", async () => {
    const answer = await startApp();

    await answer(unpublished());

    expect(screen.getByText(EXAMPLE)).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says the load failed, without an example or tabs, and loads on Try again", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();

    await answer(failed());

    expect(screen.getByRole("alert").textContent).toBe(`${FAILED}Something went wrong on the server. Try again in a moment.`);
    expect(screen.queryByText(EXAMPLE)).toBeNull();
    expect(screen.queryByRole("group", { name: "NBA view" })).toBeNull();
    expect(button("Import snapshot")).not.toBeNull();
    expect(button("Show example data")).not.toBeNull();

    await click("Try again");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(button("Import snapshot")).toBeNull();
    await answer(published());

    expect(screen.getByText(PUBLISHED)).toBeDefined();
  });

  it("says a published file of another version can't be read", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();

    await answer(Response.json({ ...etrGoldenSnapshot, schemaVersion: 2 }));

    expect(screen.getByRole("alert").textContent).toBe(`${FAILED}The published file is a version this page can't read. Expected version 1.`);
    expect(button("Try again")).not.toBeNull();
  });

  it("dismisses a failed import's notice and keeps the lineup", async () => {
    const answer = await startApp();
    await answer(published());

    await importSnapshot({ schemaVersion: 2 });
    expect(screen.getByRole("alert").textContent).toBe("That file is a version this page can't read. Your lineup hasn't changed.");
    await importSnapshot({ rows: [] });
    expect(screen.getByRole("alert").textContent).toBe(REJECTED);
    await click("Dismiss");

    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText(PUBLISHED)).toBeDefined();
  });

  for (const [kind, response] of [
    ["is not JSON", () => new Response("<html>oops</html>", { status: 200 })],
    ["fails the parser", () => Response.json({ ...etrGoldenSnapshot, players: "nobody" })],
  ] as const) {
    it(`says a published file that ${kind} can't be read, keeping the reason for the console`, async () => {
      vi.mocked(console.error).mockImplementation(() => {});
      const answer = await startApp();

      await answer(response());

      expect(screen.getByRole("alert").textContent).toBe(`${FAILED}The published file can't be read.`);
      expect(button("Try again")).not.toBeNull();
      expect(button("Import snapshot")).not.toBeNull();
      expect(console.error).toHaveBeenCalledWith("SNAPSHOT_LOAD_FAILED", expect.any(Object));
    });
  }

  for (const [kind, value] of [["a list", []], ["null", null]] as const) {
    it(`says ${kind} is not a snapshot, rather than another version of one`, async () => {
      vi.mocked(console.error).mockImplementation(() => {});
      const answer = await startApp();
      await answer(failed());

      await importSnapshot(value);
      expect(screen.getByText("That file isn't a valid snapshot.")).toBeDefined();

      await click("Try again");
      await answer(Response.json(value));
      expect(screen.getByRole("alert").textContent).toBe(`${FAILED}The published file can't be read.`);
    });
  }

  it("says a failed import's kind, and keeps quiet about a lineup that isn't there", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();
    await answer(failed());

    await importSnapshot({ schemaVersion: 2 });
    expect(screen.getByText("That file is a version this page can't read.")).toBeDefined();
    await importSnapshot({ rows: [] });
    expect(screen.getByText("That file isn't a valid snapshot.")).toBeDefined();
    expect(console.error).toHaveBeenCalledWith("SNAPSHOT_IMPORT_FAILED", expect.any(Object));
  });

  it("shows the example after a failure when asked", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();
    await answer(failed());

    await click("Show example data");

    expect(screen.getByText(EXAMPLE)).toBeDefined();
  });

  it("imports after a failure, keeping the failure on screen if the file is rejected", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();
    await answer(failed());

    await importSnapshot({ schemaVersion: 2 });
    expect(screen.getByText("That file is a version this page can't read.")).toBeDefined();
    expect(screen.getByText(FAILED)).toBeDefined();

    await importSnapshot({ ...etrGoldenSnapshot, slate: { ...etrGoldenSnapshot.slate, name: "Imported slate" } });

    expect(screen.getByText("Imported Imported slate.").getAttribute("role")).toBe("status");
    expect(screen.getByText(PUBLISHED)).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says no snapshot is loaded after the published one is cleared", async () => {
    const answer = await startApp();
    await answer(published());

    await act(async () => { screen.getByText("Clear imported snapshot").click(); });

    expect(screen.getByText("No snapshot loaded")).toBeDefined();
  });
});
