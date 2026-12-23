// @vitest-environment node
import { createServer, type ViteDevServer } from "vite";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

let server: ViteDevServer;

/** Requests `path` from a dev server started with the repo's Vite config. */
const get = (path: string) => fetch(new URL(path, server.resolvedUrls!.local[0]));

beforeAll(async () => {
  server = await createServer({ logLevel: "silent", server: { host: "127.0.0.1", port: 0 } });
  await server.listen();
});
afterAll(() => server.close());

describe("the dev server, which runs no Worker", () => {
  it.each(["/api/snapshot", "/api/nfl/main", "/api/nfl/showdown", "/api/other"])("answers 404 to %s, not the app's HTML", async (path) => {
    const response = await get(path);

    expect(response.status).toBe(404);
    expect(await response.text()).toBe("Not Found");
  });

  it("still serves the app", async () => {
    const response = await get("/");

    expect(response.status).toBe(200);
    expect(await response.text()).toContain('<div id="root">');
  });
});
