// Solve a pool JSON with the browser solver, as the solver worker does, and print
// {"objective", "salary", "playerIds"} as JSON. Used by test_optimizer_drift.py.
// Usage: node tests/optimizer_drift/solve_browser.mjs <pool.json>
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import loadHighs from "highs";
import { runnerImport } from "vite";

const players = JSON.parse(readFileSync(process.argv[2], "utf8"));
const solverPath = fileURLToPath(new URL("../../web/src/solver.ts", import.meta.url));
const { module: solver } = await runnerImport(solverPath, { configFile: false, logLevel: "silent" });

const highs = await loadHighs();
const { lp, variables } = solver.buildLp(players);
const output = highs.solve(lp, { output_flag: false, presolve: "on" });
const outcome = solver.classifySolveResult(output.Status, output.Columns, variables);
if (outcome.kind !== "success") throw new Error(`Browser solver found no lineup: ${outcome.detail}`);

const { objective, salary, picks } = outcome.result;
console.log(JSON.stringify({ objective, salary, playerIds: picks.map(({ player }) => player.id) }));
