import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-main.json";

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  document.body.innerHTML = '<div id="root"></div>';
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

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
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/snapshot"]);
  });

  it("keeps NBA locks and exclusions while the user looks at NFL", async () => {
    await start(() => Response.json(main));
    await click("Customize this slate");
    await click("Exclude Nikola Jokic");
    await click(/Slate overview/);

    await click("NFL");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    expect(screen.getByText("Sample Quarterback")).toBeDefined();
    await click("NBA");
    await click("Customize this slate");

    expect(screen.getByRole("button", { name: "Include Nikola Jokic" })).toBeDefined();
  });

  it("leaves the NBA view alone when NFL fails to load", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    await start(() => new Response("", { status: 503 }));

    await click("NFL");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 20)); });
    expect(screen.getByRole("alert").textContent).toBe("Couldn't load the NFL projections.");
    await click("NBA");

    expect(screen.getByText("Synthetic example snapshot")).toBeDefined();
  });
});
