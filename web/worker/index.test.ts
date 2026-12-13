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

  // Each case uses a team no other test verified against, so no keys are cached for it.
  it.each([
    ["the network fails", "offline-team", async () => { throw new TypeError("fetch failed"); }, "fetch failed"],
    ["the certs endpoint errors", "erroring-team", async () => new Response("oops", { status: 500 }), "Expected 200 OK from the JSON Web Key Set HTTP response"],
    ["the certs are not JSON", "garbled-team", async () => new Response("<!doctype html>"), "Failed to parse the JSON Web Key Set HTTP response as JSON"],
    ["the certs are not a key set", "keyless-team", async () => Response.json({}), "JSON Web Key Set malformed"],
  ])("answers 503 without reading R2 when %s", async (_label, name, certs, reason) => {
    const team = `https://${name}.cloudflareaccess.com`;
    vi.stubGlobal("fetch", vi.fn(certs));
    vi.spyOn(console, "error").mockImplementation(() => {});
    const env = fakeEnv({ ACCESS_TEAM_DOMAIN: team });

    const response = await deployed.fetch(snapshotRequest(await accessToken({ iss: team })), env);

    expect(response.status).toBe(503);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
    expect(vi.mocked(console.error).mock.calls).toEqual([[`ACCESS_KEYS_UNAVAILABLE reason=${reason}`]]);
    expect(console.warn).not.toHaveBeenCalled();
  });

  it("answers 403, not 503, when the fetched keys hold none for the token", async () => {
    const team = "https://rotated-team.cloudflareaccess.com";
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ keys: [] })));
    const env = fakeEnv({ ACCESS_TEAM_DOMAIN: team });

    const response = await deployed.fetch(snapshotRequest(await accessToken({ iss: team })), env);

    expect(response.status).toBe(403);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
    expect(vi.mocked(console.warn).mock.calls).toEqual([["ACCESS_DENIED reason=no applicable key found in the JSON Web Key Set"]]);
  });

  it("answers 403 and logs why when the team domain is not a URL, and never reads R2", async () => {
    const env = fakeEnv({ ACCESS_TEAM_DOMAIN: "example-team.cloudflareaccess.com" });

    const response = await deployed.fetch(snapshotRequest(await accessToken()), env);

    expect(response.status).toBe(403);
    expect(env.SNAPSHOT_BUCKET.get).not.toHaveBeenCalled();
    expect(vi.mocked(console.warn).mock.calls).toEqual([["ACCESS_DENIED reason=Invalid URL"]]);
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
