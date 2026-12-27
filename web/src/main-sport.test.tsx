import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-small-main.json";
import { FakeWorker } from "./fake-worker";

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("Worker", FakeWorker);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

/** Loads the page afresh, as a first visit or a reload does, and returns the addresses it asks for. */
async function load() {
  vi.resetModules();
  document.body.innerHTML = '<div id="root"></div>';
  const fetchMock = vi.fn(async (url: string) => (url === "/api/nfl/main" ? Response.json(main) : new Response("", { status: 404 })));
  vi.stubGlobal("fetch", fetchMock);
  await act(async () => { await import("./main"); await settle(); });
  return () => fetchMock.mock.calls.map(([url]) => url);
}

const click = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); await settle(); });
const sport = () => ["NBA", "NFL"].find((name) => screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true");

describe("the sport the page opens on", () => {
  it("is NBA on a first visit", async () => {
    await load();

    expect(sport()).toBe("NBA");
  });

  it("is NFL after a reload on NFL, with no NBA data asked for until NBA is opened", async () => {
    await load();
    await click("NFL");

    const asked = await load();

    expect(sport()).toBe("NFL");
    expect(document.title).toBe("NFL lineup");
    expect(screen.getByRole("region", { name: "NFL projections" })).toBeDefined();
    expect(asked()).not.toContain("/api/snapshot");

    await click("NBA");
    expect(screen.getByText("Example data")).toBeDefined();
    await click("NFL");
    await click("NBA");
    expect(asked().filter((url) => url === "/api/snapshot")).toHaveLength(1);
  });

  it("is NBA again after a reload once the user went back to it", async () => {
    await load();
    await click("NFL");
    await click("NBA");

    await load();

    expect(sport()).toBe("NBA");
  });

  it("is NBA when the saved value is not a sport", async () => {
    localStorage.setItem("open-sport", "cricket");

    await load();

    expect(sport()).toBe("NBA");
  });

  it("is NBA when storage is blocked, and the switch still works", async () => {
    const blocked = () => { throw new DOMException("blocked", "SecurityError"); };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
    await load();
    expect(sport()).toBe("NBA");

    await click("NFL");

    expect(sport()).toBe("NFL");
    expect(screen.getByRole("region", { name: "NFL projections" })).toBeDefined();
  });
});
