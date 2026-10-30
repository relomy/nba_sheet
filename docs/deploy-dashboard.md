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

Set `SKIP_DEPENDENCY_INSTALL` to `true` in **Settings > Build > Build Variables
and Secrets**. The repository also contains a Python project, so automatic
dependency detection may run `uv sync` even though this dashboard only needs
Node.js; skipping automatic installation avoids coupling the frontend build to
the Python toolchain. The build command installs the locked frontend dependencies
with `npm ci` and builds the Vite app. Wrangler then reads `wrangler.jsonc` and
uploads `dist/`. A push to the configured production branch can publish
immediately, so check the production branch selection before enabling automatic
builds. Preview branch behavior can be set separately in the Workers Builds
settings.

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
