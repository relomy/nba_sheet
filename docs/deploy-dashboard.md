# Deploy the browser dashboard to Cloudflare Workers

The dashboard is a static Vite app served from Cloudflare Workers Static Assets.
The build writes `dist/`; it does not fetch Google Sheets data or need backend
credentials. The Cloudflare config and deploy command are in the repository so
the same settings work locally and in Workers Builds.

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
with `npm ci` and builds the Vite app. Wrangler then reads `wrangler.jsonc` and
uploads `dist/`. A push to the configured production branch can publish
immediately, so check the production branch selection before enabling automatic
builds. Configure the feature branch as a preview branch in Workers Builds to
get a branch preview. The top-level `previews: {}` block in `wrangler.jsonc`
enables Wrangler Previews for this static app, which uses only top-level Worker
settings. Wrangler Previews are separate from Workers Builds branch previews;
deploying a feature branch with `npx wrangler deploy` is still a deployment, so
use the preview workflow for feature branches and reserve production deploys for
the configured production branch.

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

## Snapshot object

The uploader (`docs/browser-snapshot.md#upload`) and the dashboard Worker share
one R2 object. The uploader owns the writes; the Worker only reads. The Worker
does not serve the object yet, so it stays private.

- **Bucket:** the uploader's `R2_BUCKET`; the Worker's R2 binding must name the
  same bucket.
- **Key:** `browser_snapshot.json`, with content type `application/json`.

Renaming either on one side breaks the other silently.

## Reading build logs

When the `Workers Builds: nba-sheet-dashboard` check fails, run
`scripts/cf-build-log.sh <check-run details_url>` to print its log. It needs a
read-only token (account permission "Workers CI Read") in the keychain; with
none it prints the setup command.
