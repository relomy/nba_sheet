import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-small-main.json";
import { FakeWorker } from "./fake-worker";

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  localStorage.setItem("nfl-open-tab", "players");
  vi.stubGlobal("Worker", FakeWorker);
  document.body.innerHTML = '<div id="root"></div>';
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const tab = (name: string) => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NBA view" })).getByRole("button", { name })); });
const click = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });

async function start(nfl: () => Response) {
  const fetchMock = vi.fn(async (url: string) => (url.startsWith("/api/nfl/") ? nfl() : new Response("", { status: 404 })));
  vi.stubGlobal("fetch", fetchMock);
  await act(async () => { await import("./main"); await new Promise((resolve) => setTimeout(resolve, 20)); });
  return fetchMock;
}

describe("the NBA / NFL switch", () => {
  it("opens on NBA and asks for no NFL data until NFL is chosen", async () => {
    const fetchMock = await start(() => Response.json(main));

    expect(screen.getByRole("button", { name: "NBA" }).getAttribute("aria-pressed")).toBe("true");
    expect(fetchMock.mock.calls.map(([url]) => url).filter((url) => url !== "/api/etr-status")).toEqual(["/api/snapshot"]);
  });

  it("keeps NBA locks and exclusions while the user looks at NFL", async () => {
    await start(() => Response.json(main));
    await tab("Players");
    await click("Edit Nikola Jokic");
    await click("Exclude");

    await click("NFL");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    expect(screen.getByText("Sample Quarterback")).toBeDefined();
    await click("NBA");

    expect(screen.getByRole("button", { name: "Excluded" })).toBeDefined();
  });

  it("describes each lineup tab with its own total while both sports are mounted", async () => {
    localStorage.clear();
    await start(() => Response.json(main));
    await click("NFL");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    await click("NBA");

    const builtIn = screen.getByRole("button", { name: "Built-in" });
    const described = document.getElementById(builtIn.getAttribute("aria-describedby")!)!;
    expect(builtIn.contains(described)).toBe(true);
  });

  it("leaves the NBA view alone when NFL fails to load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    await start(() => new Response("", { status: 503 }));

    await click("NFL");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    expect(screen.getByRole("alert").textContent).toContain("Something went wrong on the server.");
    await click("NBA");

    expect(screen.getByText("Example data")).toBeDefined();
  });
});
