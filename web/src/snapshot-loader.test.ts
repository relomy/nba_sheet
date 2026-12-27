import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import etrGoldenSnapshot from "../fixtures/etr-golden-snapshot.json";
import { failureText, fetchSnapshot } from "./snapshot-loader";

const UNREACHABLE = { status: "failed", notice: "Couldn't load the latest snapshot." };

beforeEach(() => vi.spyOn(console, "error").mockImplementation(() => {}));
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("loading the published snapshot", () => {
  it("loads a valid /api/snapshot response as a real snapshot", async () => {
    const fetched = vi.fn(async (_url: string, _init?: RequestInit) => Response.json(etrGoldenSnapshot));
    vi.stubGlobal("fetch", fetched);

    const result = await fetchSnapshot();

    expect(fetched.mock.calls.map(([url]) => url)).toEqual(["/api/snapshot"]);
    expect(result).toMatchObject({
      status: "loaded",
      snapshot: { snapshotId: "draftkings-classic-nba-main-2026-12-04", source: { name: "ETR", updatedAt: "2026-12-04T19:05:00Z" } },
    });
    expect(console.error).not.toHaveBeenCalled();
  });

  it("reports nothing published on a 404 in the deployed build, without logging a failure", async () => {
    vi.stubEnv("DEV", false);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("Not Found", { status: 404 })));

    expect(await fetchSnapshot()).toEqual({ status: "unpublished" });
    expect(console.error).not.toHaveBeenCalled();
  });

  it("gives the dev server the example on a 404", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("Not Found", { status: 404 })));

    expect(await fetchSnapshot()).toMatchObject({ status: "example", snapshot: { snapshotId: expect.stringMatching(/^synthetic-/) } });
  });

  it.each([
    ["the request is refused (403)", async () => new Response("Forbidden", { status: 403 }), "HTTP 403"],
    ["an error status carries a valid snapshot", async () => Response.json(etrGoldenSnapshot, { status: 500 }), "HTTP 500"],
    ["the network fails", async () => { throw new TypeError("Failed to fetch"); }, "Failed to fetch"],
  ])("reports and logs a failure when %s", async (_label, respond, reason) => {
    vi.stubGlobal("fetch", vi.fn(respond));

    expect(await fetchSnapshot()).toEqual(UNREACHABLE);
    expect(vi.mocked(console.error).mock.calls).toEqual([["SNAPSHOT_LOAD_FAILED", expect.objectContaining({ message: expect.stringContaining(reason) })]]);
  });

  it("reports a body that is not JSON as a file that can't be read, not a lost connection", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<!doctype html>")));

    const result = await fetchSnapshot();

    expect(result).toMatchObject({ status: "failed" });
    expect(failureText((result as { notice: string }).notice)).toBe("The published file can't be read.");
    expect(vi.mocked(console.error).mock.calls).toEqual([["SNAPSHOT_LOAD_FAILED", expect.objectContaining({ message: expect.stringContaining("is not valid JSON") })]]);
  });

  it("gives up on a request that never answers", async () => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(init.signal!.reason));
    })));

    expect(await fetchSnapshot(10)).toEqual(UNREACHABLE);
  });

  it("reports and logs why the parser rejects a snapshot", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ ...etrGoldenSnapshot, schemaVersion: 2 })));

    expect(await fetchSnapshot()).toEqual({ status: "failed", notice: "Couldn't load the latest snapshot. Unsupported snapshot schema. Expected version 1." });
    expect(vi.mocked(console.error).mock.calls).toEqual([["SNAPSHOT_LOAD_FAILED", expect.objectContaining({ message: "Unsupported snapshot schema. Expected version 1." })]]);
  });
});
