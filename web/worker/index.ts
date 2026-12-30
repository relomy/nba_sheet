import { createRemoteJWKSet, errors, jwtVerify, type JWTVerifyGetKey } from "jose";

export type Env = {
  ASSETS: { fetch(request: Request): Promise<Response> };
  SNAPSHOT_BUCKET: { get(key: string): Promise<{ body: ReadableStream } | null> };
  ACCESS_TEAM_DOMAIN?: string;
  ACCESS_AUD?: string;
};

// The uploader writes these keys (src/nba_sheet/services/snapshot_upload.py); renaming either side breaks the other silently.
const OBJECT_KEYS: Record<string, string> = {
  "/api/snapshot": "browser_snapshot.json",
  "/api/nfl/main": "nfl_main.json",
  "/api/nfl/mini": "nfl_mini.json",
  "/api/nfl/showdown": "nfl_showdown.json",
  "/api/etr-status": "etr_status.json",
};

type KeysFor = (teamDomain: string) => JWTVerifyGetKey;

/** `denied` is the request's or the settings' fault; `keys-unavailable` means the token could not be judged. */
type AccessOutcome =
  | { status: "ok" }
  | { status: "denied"; reason?: string }
  | { status: "keys-unavailable"; reason: string };

async function verifyAccess(request: Request, env: Env, keysFor: KeysFor): Promise<AccessOutcome> {
  const token = request.headers.get("Cf-Access-Jwt-Assertion");
  const { ACCESS_TEAM_DOMAIN: issuer, ACCESS_AUD: audience } = env;
  // Fail closed: jose skips the issuer or audience check when its expected value is undefined.
  if (!token || !issuer || !audience) return { status: "denied" };
  let keysUnavailable = false;
  try {
    const keys = keysFor(issuer);
    const lookUpKey: JWTVerifyGetKey = async (header, jws) => {
      try {
        return await keys(header, jws);
      } catch (error) {
        // Keys that hold no single match condemn the token; any other lookup failure is on the keys' side.
        keysUnavailable = !(error instanceof errors.JWKSNoMatchingKey || error instanceof errors.JWKSMultipleMatchingKeys);
        throw error;
      }
    };
    await jwtVerify(token, lookUpKey, { algorithms: ["RS256"], issuer, audience, requiredClaims: ["exp"] });
    return { status: "ok" };
  } catch (error) {
    // Only the message: jose errors also carry the token's claims, which include the user's email.
    const reason = error instanceof Error ? error.message : String(error);
    return { status: keysUnavailable ? "keys-unavailable" : "denied", reason };
  }
}

export function createWorker(keysFor: KeysFor) {
  return {
    async fetch(request: Request, env: Env): Promise<Response> {
      const key = OBJECT_KEYS[new URL(request.url).pathname];
      if (key === undefined) return env.ASSETS.fetch(request);
      const access = await verifyAccess(request, env, keysFor);
      if (access.status === "keys-unavailable") {
        console.error(`ACCESS_KEYS_UNAVAILABLE reason=${access.reason}`);
        return new Response("Service Unavailable", { status: 503 });
      }
      if (access.status === "denied") {
        if (access.reason) console.warn(`ACCESS_DENIED reason=${access.reason}`);
        return new Response("Forbidden", { status: 403 });
      }
      if (request.method !== "GET") return new Response("Method Not Allowed", { status: 405, headers: { allow: "GET" } });
      const object = await env.SNAPSHOT_BUCKET.get(key);
      if (!object) return new Response("Not Found", { status: 404 });
      return new Response(object.body, { headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });
    },
  };
}

// jose caches fetched keys inside each key set, so keep one per team domain for the isolate's lifetime.
const remoteKeys = new Map<string, JWTVerifyGetKey>();

function remoteKeysFor(teamDomain: string): JWTVerifyGetKey {
  let keys = remoteKeys.get(teamDomain);
  if (!keys) {
    keys = createRemoteJWKSet(new URL(`${teamDomain}/cdn-cgi/access/certs`));
    remoteKeys.set(teamDomain, keys);
  }
  return keys;
}

export default createWorker(remoteKeysFor);
