// @vitest-environment node
import { createLocalJWKSet, exportJWK, generateKeyPair, SignJWT, type JSONWebKeySet } from "jose";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import deployed, { createWorker, type Env } from "./index";

const TEAM_DOMAIN = "https://example-team.cloudflareaccess.com";
const AUD = "test-aud-tag";

let signingKey: CryptoKey;
let jwks: JSONWebKeySet;
let teamKeys: ReturnType<typeof createLocalJWKSet>;

beforeAll(async () => {
  const pair = await generateKeyPair("RS256");
  signingKey = pair.privateKey;
  jwks = { keys: [{ ...(await exportJWK(pair.publicKey)), kid: "current", alg: "RS256" }] };
  teamKeys = createLocalJWKSet(jwks);
});

beforeEach(() => vi.spyOn(console, "warn").mockImplementation(() => {}));
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const inSeconds = (seconds: number) => Math.floor(Date.now() / 1000) + seconds;

/** An Access application token; `claims` and `key` override the valid defaults. */
function accessToken(claims: Record<string, unknown> = {}, key: CryptoKey = signingKey) {
  return new SignJWT({ iss: TEAM_DOMAIN, aud: [AUD], iat: inSeconds(0), nbf: inSeconds(-60), exp: inSeconds(3600), ...claims })
    .setProtectedHeader({ alg: "RS256", kid: "current" })
    .sign(key);
}

const worker = () => createWorker(() => teamKeys);

function fakeEnv(overrides: Partial<Env> = {}) {
  return {
    ACCESS_TEAM_DOMAIN: TEAM_DOMAIN,
    ACCESS_AUD: AUD,
    SNAPSHOT_BUCKET: { get: vi.fn(async (_key: string) => null) },
    ASSETS: { fetch: vi.fn(async (_request: Request) => new Response("asset")) },
    ...overrides,
  };
}

function snapshotRequest(token?: string, method = "GET") {
  return new Request("https://dashboard.example/api/snapshot", { method, headers: token ? { "Cf-Access-Jwt-Assertion": token } : {} });
}

describe("GET /api/snapshot without a valid Access token", () => {
  it("answers 403 to a request with no token and never reads R2", async () => {
    const env = fakeEnv();

    const response = await worker().fetch(snapshotRequest(), env);

    expect(response.status).toBe(403);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });

  it.each([
    ["is not a JWT", async () => "not-a-jwt"],
    ["has a signature from another key", async () => accessToken({}, (await generateKeyPair("RS256")).privateKey)],
    ["comes from another team", async () => accessToken({ iss: "https://other-team.cloudflareaccess.com" })],
    ["is for another application", async () => accessToken({ aud: ["other-aud-tag"] })],
    ["has expired", async () => accessToken({ exp: inSeconds(-60) })],
    ["is not valid yet", async () => accessToken({ nbf: inSeconds(3600) })],
    ["never expires", async () => accessToken({ exp: undefined })],
  ])("answers 403 when the token %s, and never reads R2", async (_label, token) => {
    const env = fakeEnv();

    const response = await worker().fetch(snapshotRequest(await token()), env);

    expect(response.status).toBe(403);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });

  it.each([
    ["ACCESS_TEAM_DOMAIN is missing", { ACCESS_TEAM_DOMAIN: undefined }],
    ["ACCESS_TEAM_DOMAIN is empty", { ACCESS_TEAM_DOMAIN: "" }],
    ["ACCESS_AUD is missing", { ACCESS_AUD: undefined }],
    ["ACCESS_AUD is empty", { ACCESS_AUD: "" }],
  ])("answers 403 to an otherwise valid token when %s, and never reads R2", async (_label, settings) => {
    const env = fakeEnv(settings);

    const response = await worker().fetch(snapshotRequest(await accessToken()), env);

    expect(response.status).toBe(403);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });
});

describe("GET /api/snapshot with a valid Access token", () => {
  it("returns the stored object's exact body as uncached JSON", async () => {
    const stored = '{ "schemaVersion": 1,  "snapshotId": "exact-bytes" }\n';
    const get = vi.fn(async (_key: string) => ({ body: new Response(stored).body! }));

    const response = await worker().fetch(snapshotRequest(await accessToken()), fakeEnv({ SNAPSHOT_BUCKET: { get } }));

    expect(response.status).toBe(200);
    expect(await response.text()).toBe(stored);
    expect(response.headers.get("content-type")).toBe("application/json; charset=utf-8");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(get.mock.calls).toEqual([["browser_snapshot.json"]]);
  });

  it("answers 404 when no snapshot has been uploaded", async () => {
    const response = await worker().fetch(snapshotRequest(await accessToken()), fakeEnv());

    expect(response.status).toBe(404);
  });

  it.each(["POST", "PUT", "DELETE", "HEAD"])("answers 405 to %s and never reads R2", async (method) => {
    const env = fakeEnv();

    const response = await worker().fetch(snapshotRequest(await accessToken(), method), env);

    expect(response.status).toBe(405);
    expect(response.headers.get("allow")).toBe("GET");
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });
});

describe("the deployed Worker", () => {
  it("verifies against the keys the team domain publishes", async () => {
    const certs = vi.fn(async (_url: string) => Response.json(jwks));
    vi.stubGlobal("fetch", certs);

    const response = await deployed.fetch(snapshotRequest(await accessToken()), fakeEnv());

    expect(response.status).toBe(404);
    expect(certs.mock.calls.map(([url]) => url)).toEqual([`${TEAM_DOMAIN}/cdn-cgi/access/certs`]);
  });

  it("fetches a team's keys once and reuses them on later requests", async () => {
    const team = "https://cached-team.cloudflareaccess.com";
    const certs = vi.fn(async (_url: string) => Response.json(jwks));
    vi.stubGlobal("fetch", certs);
    const env = fakeEnv({ ACCESS_TEAM_DOMAIN: team });

    const first = await deployed.fetch(snapshotRequest(await accessToken({ iss: team })), env);
    const second = await deployed.fetch(snapshotRequest(await accessToken({ iss: team })), env);

    expect([first.status, second.status]).toEqual([404, 404]);
    expect(certs.mock.calls.map(([url]) => url)).toEqual([`${team}/cdn-cgi/access/certs`]);
  });

  it.each([
    // A team no earlier test verified against, so no keys are cached for it.
    ["the keys cannot be fetched", { ACCESS_TEAM_DOMAIN: "https://unreachable-team.cloudflareaccess.com" }, "fetch failed"],
    ["the team domain is not a URL", { ACCESS_TEAM_DOMAIN: "example-team.cloudflareaccess.com" }, "Invalid URL"],
  ])("answers 403 and logs why when %s, and never reads R2", async (_label, settings, reason) => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
    const env = fakeEnv(settings);

    const response = await deployed.fetch(snapshotRequest(await accessToken()), env);

    expect(response.status).toBe(403);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
    expect(vi.mocked(console.warn).mock.calls).toEqual([[`ACCESS_DENIED reason=${reason}`]]);
  });
});

describe("any other path", () => {
  it.each(["/", "/customize", "/api/other", "/api/snapshot/"])("passes %s to the static assets unchanged", async (path) => {
    const request = new Request(`https://dashboard.example${path}`);
    const asset = new Response("asset");
    const assets = vi.fn(async (_request: Request) => asset);
    const env = fakeEnv({ ASSETS: { fetch: assets } });

    const response = await worker().fetch(request, env);

    expect(response).toBe(asset);
    expect(assets.mock.calls).toEqual([[request]]);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
  });
});
