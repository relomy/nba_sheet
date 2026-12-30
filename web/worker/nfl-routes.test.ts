// @vitest-environment node
import { createLocalJWKSet, exportJWK, generateKeyPair, SignJWT } from "jose";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createWorker, type Env } from "./index";

const TEAM_DOMAIN = "https://example-team.cloudflareaccess.com";
const AUD = "test-aud-tag";
const ROUTES = [
  ["/api/nfl/main", "nfl_main.json"],
  ["/api/nfl/mini", "nfl_mini.json"],
  ["/api/nfl/showdown", "nfl_showdown.json"],
  ["/api/etr-status", "etr_status.json"],
] as const;

let signingKey: CryptoKey;
let worker: ReturnType<typeof createWorker>;

beforeAll(async () => {
  const pair = await generateKeyPair("RS256");
  signingKey = pair.privateKey;
  const keys = createLocalJWKSet({ keys: [{ ...(await exportJWK(pair.publicKey)), kid: "current", alg: "RS256" }] });
  worker = createWorker(() => keys);
});
beforeEach(() => vi.spyOn(console, "warn").mockImplementation(() => {}));

const now = () => Math.floor(Date.now() / 1000);
const token = () => new SignJWT({ iss: TEAM_DOMAIN, aud: [AUD], iat: now(), exp: now() + 3600 }).setProtectedHeader({ alg: "RS256", kid: "current" }).sign(signingKey);
const env = (get: (key: string) => Promise<{ body: ReadableStream } | null> = async () => null): Env => ({
  ACCESS_TEAM_DOMAIN: TEAM_DOMAIN,
  ACCESS_AUD: AUD,
  SNAPSHOT_BUCKET: { get: vi.fn(get) },
  ASSETS: { fetch: vi.fn(async () => new Response("asset")) },
});
const request = (path: string, jwt?: string, method = "GET") => new Request(`https://dashboard.example${path}`, { method, headers: jwt ? { "Cf-Access-Jwt-Assertion": jwt } : {} });

describe.each(ROUTES)("GET %s", (path, key) => {
  it("answers 403 without a valid Access token and never reads R2", async () => {
    const e = env();

    expect((await worker.fetch(request(path), e)).status).toBe(403);
    expect((await worker.fetch(request(path, "not-a-jwt"), e)).status).toBe(403);
    expect(e.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });

  it("returns the stored object's exact body as uncached JSON from its own key", async () => {
    const stored = '{ "version": 1,  "source": "exact-bytes" }\n';
    const e = env(async () => ({ body: new Response(stored).body! }));

    const response = await worker.fetch(request(path, await token()), e);

    expect(response.status).toBe(200);
    expect(await response.text()).toBe(stored);
    expect(response.headers.get("content-type")).toBe("application/json; charset=utf-8");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(vi.mocked(e.SNAPSHOT_BUCKET.get).mock.calls).toEqual([[key]]);
  });

  it("answers 404 when nothing is uploaded", async () => {
    expect((await worker.fetch(request(path, await token()), env())).status).toBe(404);
  });

  it("answers 405 to a write and never reads R2", async () => {
    const e = env();

    const response = await worker.fetch(request(path, await token(), "POST"), e);

    expect(response.status).toBe(405);
    expect(e.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });

  it("answers 503 when the signing keys can't be fetched", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const unavailable = createWorker(() => async () => { throw new TypeError("fetch failed"); });
    const e = env();

    const response = await unavailable.fetch(request(path, await token()), e);

    expect(response.status).toBe(503);
    expect(e.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });
});
