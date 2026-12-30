# Deploy the browser dashboard to Cloudflare Workers

The dashboard is a static Vite app served from Cloudflare Workers Static Assets,
plus a small Worker (`web/worker/index.ts`) that serves the latest browser
snapshot from R2 at `/api/snapshot`. The build writes `dist/`; it does not fetch
Google Sheets data or need backend credentials. The deployed Worker does need an
R2 bucket and two [Access variables](#access). The Cloudflare config and deploy
command are in the repository so the same settings work locally and in Workers
Builds.

## Access

The whole site, including preview and version URLs, sits behind one Cloudflare
Access application with an email allow-list and one-time-PIN login. Set it up,
and confirm it works, **before** the Worker reaches the production branch.

Set these on the Worker under **Settings > Variables and Secrets** (runtime
settings, not build variables). Keep their values out of the repository.

| Name | Value |
| --- | --- |
| `ACCESS_TEAM_DOMAIN` | `https://<team-name>.cloudflareaccess.com`, with `https://` and no trailing slash |
| `ACCESS_AUD` | the Access application's Audience (AUD) tag |

`keep_vars: true` in `wrangler.jsonc` stops a deploy from removing them.

Besides relying on Access, the Worker verifies the `Cf-Access-Jwt-Assertion`
token itself: signature against the team's published keys, issuer, audience,
expiry and not-before. It does not run for other paths, which rely on Access
alone; the static bundle holds no real data.

| `/api/snapshot` request | Response |
| --- | --- |
| No or invalid token, or either variable missing or empty | 403, without reading R2 |
| The team's signing keys cannot be fetched or read | 503, without reading R2 |
| Valid token, method other than `GET` | 405 |
| Valid token, no snapshot object | 404 |
| Valid token | 200, the object as JSON with `Cache-Control: no-store` |

A rejected token logs `ACCESS_DENIED reason=<why>`; unavailable keys log
`ACCESS_KEYS_UNAVAILABLE reason=<why>` (`npx wrangler tail`). The
dashboard shows no lineup on any non-200 response: a 404 reads as nothing
published yet, anything else as a failed load with Try again. Either screen offers
Import snapshot and Show example data; the deployed build never shows the
synthetic example unasked.

## Bindings

| Binding | Resource |
| --- | --- |
| `ASSETS` | `dist/`, with SPA fallback; the Worker runs first only for `/api/*` |
| `SNAPSHOT_BUCKET` | R2 bucket `nba-sheet-snapshot`, see [Snapshot object](#snapshot-object) |

## Workers Builds settings

Connect the repository in Cloudflare Workers & Pages and configure:

- **Root directory:** `/`
- **Build variable:** `SKIP_DEPENDENCY_INSTALL=true`
- **Build command:** `npm ci && npm run build`
- **Deploy command:** `npx wrangler deploy`
- **Production branch:** the branch intended to publish the dashboard (usually
  `main`)

Set the build variable and build command on **both** the **Production** and
**Previews Base** tabs under **Settings > Builds**; preview (PR branch) builds
do not use the Production settings, so a missing variable makes them run
`uv sync` and fail on the pinned uv version. New preview branches copy Previews
Base when first built; a branch that already has a preview keeps its own
settings, so edit that branch's settings directly (select it in the environment
switcher). **Retry build** reuses the original build's settings, so push a new
commit to pick up changed settings.

Set `SKIP_DEPENDENCY_INSTALL` to `true` in **Settings > Build > Build Variables
and Secrets**. The repository also contains a Python project, so automatic
dependency detection may run `uv sync` even though this dashboard only needs
Node.js; skipping automatic installation avoids coupling the frontend build to
the Python toolchain. The build command installs the locked frontend dependencies
with `npm ci` and builds the Vite app. Wrangler then reads `wrangler.jsonc`,
bundles the Worker and uploads `dist/`. A push to the configured production
branch deploys immediately, including the Worker that serves real data, so check
[Access](#access) and the production branch selection before enabling automatic
builds. Configure the feature branch as a preview branch in Workers Builds to
get a branch preview. Wrangler Previews (`npx wrangler preview`) take their
bindings from the `previews` block, not the top-level settings. That block is
empty, so a preview gets no snapshot bucket or Access variables: the Worker
answers 403 and the dashboard shows the failed-load screen.
`npx wrangler versions upload` and `npx wrangler deploy` use the top-level
settings, so either one runs a feature branch's code against the production
bucket: use the preview workflow for feature branches and reserve production
deploys for the configured production branch.

## Local deployment

```sh
npm ci
npm run build
npx wrangler deploy
```

Wrangler requires Cloudflare authentication for a real deployment. To inspect
the upload without publishing, run:

```sh
npm run build
npx wrangler deploy --dry-run
```

`dist/` is generated output and stays out of git. The worker's SPA fallback
serves `index.html` for client-side routes.

`npm run dev` runs no Worker; the dev server answers `/api/*` with 404, so the
app shows the synthetic example, which only the dev server does unasked.
`npx wrangler dev` runs the built app with the Worker, which answers 403 without
a valid Access token.

## Snapshot object

The uploader (`docs/browser-snapshot.md#upload`) and the dashboard Worker share
five private R2 objects in one bucket. The uploader owns the writes; the Worker only reads.

- **Bucket:** `nba-sheet-snapshot`, named in `wrangler.jsonc`; the uploader's
  `R2_BUCKET` must be the same. Create it (no jurisdiction) before the first
  deploy.
- **Keys**, each with content type `application/json`, and the Worker route that serves it behind the same Access
  check (403 without a valid token, 503 when the signing keys can't be fetched, 404 when nothing is uploaded, 405 to
  anything but GET):

  | Key | Route |
  | --- | --- |
  | `browser_snapshot.json` | `/api/snapshot` (NBA) |
  | `nfl_main.json` | `/api/nfl/main` |
  | `nfl_mini.json` | `/api/nfl/mini` |
  | `nfl_showdown.json` | `/api/nfl/showdown` |
  | `etr_status.json` | `/api/etr-status` (`docs/etr-status.md`) |

  The NFL files are described in `docs/browser-snapshot.md#nfl-files`. On the deployed site an NFL 404 says that
  slate isn't there yet ("No main slate yet", "ETR's projections haven't been uploaded. Another slate may be ready."); only the local dev server (`docs/TESTING.md#ui-changes`) shows labelled example data.
  The Pi needs no new cron line, credentials or bucket.

Renaming either on one side breaks the other silently.

## Reading build logs

When the `Workers Builds: nba-sheet-dashboard` check fails, run
`scripts/cf-build-log.sh <check-run details_url>` to print its log. It needs a
read-only token (account permission "Workers CI Read") in the keychain; with
none it prints the setup command.
