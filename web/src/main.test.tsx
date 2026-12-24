import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import etrGoldenSnapshot from "../fixtures/etr-golden-snapshot.json";

const EXAMPLE = "Example data";
// The golden snapshot's metric, which the example does not share.
const PUBLISHED = etrGoldenSnapshot.metric;
const NOTICE = "Couldn't load the latest snapshot; showing the example.";
const NEWER = "A newer snapshot is available, reload to load it.";

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  vi.spyOn(console, "error");
  document.body.innerHTML = '<div id="root"></div>';
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** Starts the app with `/api/snapshot` left pending until the test answers it. */
async function startApp() {
  let answer!: (response: Response) => void;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));
  await act(async () => { await import("./main"); });
  return (response: Response) => act(async () => {
    answer(response);
    // Let the body be read and parsed before asserting.
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}

const tab = (name: string) => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NBA view" })).getByRole("button", { name })); });
const click = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const published = () => Response.json(etrGoldenSnapshot);
const failed = () => new Response("Forbidden", { status: 403 });

async function importSnapshot(value: unknown) {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  const file = { text: async () => JSON.stringify(value) };
  await act(async () => { fireEvent.change(input, { target: { files: [file] } }); });
}

describe("opening the dashboard", () => {
  it("shows the synthetic example while the fetch is pending, then the published snapshot", async () => {
    const answer = await startApp();

    expect(screen.getByText(EXAMPLE)).toBeDefined();

    await answer(published());

    expect(screen.getByText(PUBLISHED)).toBeDefined();
    expect(screen.queryByText(EXAMPLE)).toBeNull();
  });

  it("keeps the example without a notice when nothing is published", async () => {
    const answer = await startApp();

    await answer(new Response("Not Found", { status: 404 }));

    expect(screen.getByText(EXAMPLE)).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the example and says so when the fetch fails", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();

    await answer(failed());

    expect(screen.getByText(EXAMPLE)).toBeDefined();
    expect(screen.getByRole("alert").textContent).toContain(NOTICE);
  });
});

describe("a late published snapshot", () => {
  it("does not replace the pool of someone working with it, and says a newer one is available", async () => {
    const answer = await startApp();
    await tab("Players");
    await click("Edit Nikola Jokic");
    await click("Exclude");
    const search = screen.getByRole<HTMLInputElement>("searchbox", { name: "Search players" });
    await act(async () => { fireEvent.change(search, { target: { value: "Jokic" } }); });
    expect(screen.queryByText(NEWER)).toBeNull();

    await answer(published());

    expect(screen.getByText(NEWER)).toBeDefined();
    expect(screen.getByRole("button", { name: "Excluded" })).toBeDefined();
    // The view was not remounted: its own state survives the notice appearing.
    expect(screen.getByRole<HTMLInputElement>("searchbox", { name: "Search players" }).value).toBe("Jokic");
    expect(screen.getByText(EXAMPLE)).toBeDefined();
  });

  it("drops the newer-snapshot notice once the user replaces the example", async () => {
    const answer = await startApp();
    await tab("Players");
    await answer(published());

    await importSnapshot(etrGoldenSnapshot);

    expect(screen.queryByText(NEWER)).toBeNull();
  });

  it("does not replace an imported snapshot", async () => {
    const answer = await startApp();
    await importSnapshot({ ...etrGoldenSnapshot, slate: { ...etrGoldenSnapshot.slate, name: "Imported slate" } });

    await answer(published());

    expect(screen.getByText("Imported slate", { exact: false, selector: ".sheet-fresh" })).toBeDefined();
    expect(screen.queryByText(NEWER)).toBeNull();
  });

  it("does not bring back an example the user hid", async () => {
    const answer = await startApp();
    await act(async () => { screen.getByText("Hide example data").click(); });

    await answer(published());

    expect(screen.getByText("No published snapshot loaded")).toBeDefined();
    expect(screen.queryByText(NEWER)).toBeNull();
  });

  it("still arrives after an import that was rejected, clearing that error as an import would", async () => {
    const answer = await startApp();
    await importSnapshot({ schemaVersion: 2 });
    expect(screen.getByRole("alert").textContent).toContain("Unsupported snapshot schema. Expected version 1.");

    await answer(published());

    expect(screen.getByText(PUBLISHED)).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("reports no failure over a snapshot the user imported", async () => {
    vi.mocked(console.error).mockImplementation(() => {});
    const answer = await startApp();
    await importSnapshot(etrGoldenSnapshot);

    await answer(failed());

    expect(screen.queryByRole("alert")).toBeNull();
  });
});
