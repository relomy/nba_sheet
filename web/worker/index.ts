import { createRemoteJWKSet, jwtVerify, type JWTVerifyGetKey } from "jose";

export type Env = {
  ASSETS: { fetch(request: Request): Promise<Response> };
  SNAPSHOT_BUCKET: { get(key: string): Promise<{ body: ReadableStream } | null> };
  ACCESS_TEAM_DOMAIN?: string;
  ACCESS_AUD?: string;
};

// The uploader writes this key (src/nba_sheet/services/snapshot_upload.py); renaming either side breaks the other silently.
const SNAPSHOT_KEY = "browser_snapshot.json";

type KeysFor = (teamDomain: string) => JWTVerifyGetKey;

async function verifyAccessOrLogDenial(request: Request, env: Env, keysFor: KeysFor): Promise<boolean> {
  const token = request.headers.get("Cf-Access-Jwt-Assertion");
  const { ACCESS_TEAM_DOMAIN: issuer, ACCESS_AUD: audience } = env;
  // Fail closed: jose skips the issuer or audience check when its expected value is undefined.
  if (!token || !issuer || !audience) return false;
  try {
    await jwtVerify(token, keysFor(issuer), { algorithms: ["RS256"], issuer, audience, requiredClaims: ["exp"] });
    return true;
  } catch (error) {
    // Only the message: jose errors also carry the token's claims, which include the user's email.
    console.warn(`ACCESS_DENIED reason=${error instanceof Error ? error.message : String(error)}`);
    return false;
  }
}

export function createWorker(keysFor: KeysFor) {
  return {
    async fetch(request: Request, env: Env): Promise<Response> {
      if (new URL(request.url).pathname !== "/api/snapshot") return env.ASSETS.fetch(request);
      if (!(await verifyAccessOrLogDenial(request, env, keysFor))) return new Response("Forbidden", { status: 403 });
      if (request.method !== "GET") return new Response("Method Not Allowed", { status: 405, headers: { allow: "GET" } });
      const object = await env.SNAPSHOT_BUCKET.get(SNAPSHOT_KEY);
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
