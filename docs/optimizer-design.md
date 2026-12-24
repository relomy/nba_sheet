# Browser optimizer first slice

## Direction

Build a focused, premium-feeling DraftKings slate workspace: a compact top bar for slate context, a searchable player pool with clear decision states, and a persistent lineup rail that makes the eight slots, cap usage, and projection legible at a glance. Use a dark ink canvas, warm graphite panels, a restrained volt-lime accent, and typography that favors scan speed over decoration. On narrow screens the lineup rail moves above the player pool; controls remain keyboard reachable and state is never conveyed by color alone.

## First-slice scope

- One local synthetic slate and one optimized DraftKings lineup.
- Search, team and position filters, sortable player columns, projection overrides with reset, player locks, and exclusions.
- An exact 8-slot solve in a worker using HiGHS WASM; show solving, cancellation, infeasibility, and solver errors as explicit states.
- Persistent lineup summary: selected players, salary used/remaining, projected points, and filled slots.
- No live data, Pi/Sheets integration, saved configurations, exports, stacking, or multiple lineups.

## Optimizer contract audited from Python

`src/nba_sheet/services/implementations/optimizer.py` builds binary player/slot variables. The standard roster has one each at PG, SG, SF, PF, C, G, F, and UTIL; a player can occupy at most one slot; total salary is at most $50,000; each slot is filled exactly; slot eligibility derives from `DK Position`; only players with positive selected metric can fill slots or contribute objective points. Required and ignored player inputs exist, but this first UI uses locks and excludes. The current code has no team or stack rules. Python permits zero-salary players and ignores non-positive point players in roster eligibility, so the browser model must preserve those details.

The browser model uses one binary variable per player/slot pair (equivalent to Python's player/position assignment variables), exact slot sums, a per-player at-most-one sum, and a salary cap. The objective sums the effective projection for selected players. Tie-breaking is solver-dependent; parity is defined by feasibility and objective value, not exact player identity when optima tie.

## Verification

Keep a deterministic slate fixture shared with a Python PuLP reference result. Verify feasibility, slot eligibility, salary, objective parity, locks/exclusions, projection updates, worker results/errors, and cancellation. Build output must contain the HiGHS WASM asset so the browser never depends on a development-only asset path.

## Run locally

```bash
npm install
npm run dev
```

Open the Vite URL printed in the terminal. The app uses the included synthetic slate and requires no credentials or external data service.

## Current dashboard

The NBA page is two tabs, Lineup and Players, described in [browser-snapshot.md](browser-snapshot.md#nba-pages);
it replaces the recommendation overview and the separate optimizer page this first slice led to. The bundled
recommendation is explicitly synthetic and only exercises the display and comparison flow; it is not a pipeline
recommendation. Real snapshot provenance and source time are still needed to validate pipeline parity. The JSON
shape, validation rules, local persistence scope and pipeline mapping are in
[browser-snapshot.md](browser-snapshot.md).

**Import snapshot** (in Slate details) loads a JSON export. A valid import must include a recommendation and its exact
player pool. Personal edits stay local to that snapshot version; the published recommendation never changes. Copy and
Export CSV produce practical text/CSV output of the lineup being viewed. They do not upload to DraftKings.
