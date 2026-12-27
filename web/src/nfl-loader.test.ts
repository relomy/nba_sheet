import { afterEach, describe, expect, it, vi } from "vitest";
import main from "../fixtures/synthetic-nfl-small-main.json";
import { fetchNfl } from "./nfl-loader";

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.restoreAllMocks(); });
const answer = (response: Response) => vi.stubGlobal("fetch", vi.fn(async () => response));

describe("fetchNfl", () => {
  it("loads the file from its own route", async () => {
    answer(Response.json(main));

    const result = await fetchNfl("main");

    expect(result.status).toBe("loaded");
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe("/api/nfl/main");
  });

  it("never shows example data when nothing is uploaded on the deployed site", async () => {
    vi.stubEnv("DEV", false);
    answer(new Response("Not Found", { status: 404 }));

    expect(await fetchNfl("showdown")).toEqual({ status: "unpublished" });
  });

  it("shows labelled example data on the dev server when the route answers 404", async () => {
    answer(new Response("Not Found", { status: 404 }));

    const result = await fetchNfl("showdown");

    expect(result.status).toBe("example");
  });

  it("never swaps example data in for a failure", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    answer(new Response("Forbidden", { status: 403 }));

    expect(await fetchNfl("main")).toEqual({ status: "failed", reason: "unreachable" });
  });

  it("fails on a file it cannot read", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    answer(Response.json({ ...main, version: 9 }));

    expect(await fetchNfl("main")).toEqual({ status: "failed", reason: "unsupported" });
  });
});
