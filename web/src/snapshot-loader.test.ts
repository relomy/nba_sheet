import { afterEach, describe, expect, it, vi } from "vitest";
import etrGoldenSnapshot from "../fixtures/etr-golden-snapshot.json";
import { fetchSnapshot } from "./snapshot-loader";

afterEach(() => vi.unstubAllGlobals());

describe("loading the published snapshot", () => {
  it("loads a valid /api/snapshot response as a real snapshot", async () => {
    const fetched = vi.fn(async (_url: string, _init?: RequestInit) => Response.json(etrGoldenSnapshot));
    vi.stubGlobal("fetch", fetched);

    const { snapshot, error } = await fetchSnapshot();

    expect(fetched.mock.calls.map(([url]) => url)).toEqual(["/api/snapshot"]);
    expect(snapshot.snapshotId).toBe("draftkings-classic-nba-main-2026-12-04");
    expect(snapshot.source).toEqual({ name: "ETR", updatedAt: "2026-12-04T19:05:00Z" });
    expect(error).toBe("");
  });

  it.each([
    ["the request is refused (403)", async () => new Response("Forbidden", { status: 403 })],
    ["nothing has been uploaded (404)", async () => new Response("Not Found", { status: 404 })],
    ["an error status carries a valid snapshot", async () => Response.json(etrGoldenSnapshot, { status: 500 })],
    ["the network fails", async () => { throw new TypeError("Failed to fetch"); }],
    ["the body is not JSON", async () => new Response("<!doctype html>")],
  ])("keeps the synthetic example, with no error message, when %s", async (_label, respond) => {
    vi.stubGlobal("fetch", vi.fn(respond));

    const { snapshot, error } = await fetchSnapshot();

    expect(snapshot.snapshotId).toBe("synthetic-practice-example");
    expect(error).toBe("");
  });

  it("gives up on a request that never answers", async () => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(init.signal!.reason));
    })));

    const { snapshot, error } = await fetchSnapshot(10);

    expect(snapshot.snapshotId).toBe("synthetic-practice-example");
    expect(error).toBe("");
  });

  it("keeps the synthetic example and reports why when the parser rejects the snapshot", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ ...etrGoldenSnapshot, schemaVersion: 2 })));

    const { snapshot, error } = await fetchSnapshot();

    expect(snapshot.snapshotId).toBe("synthetic-practice-example");
    expect(error).toBe("Unsupported snapshot schema. Expected version 1.");
  });
});
