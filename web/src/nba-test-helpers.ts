import { act, fireEvent, screen, within } from "@testing-library/react";
import loadHighs from "highs";
import { vi } from "vitest";
import { CONTESTS, type ContestId } from "./contests";
import type { Player } from "./model";
import { solveLineup } from "./solver";

const highs = await loadHighs();
// One solve of the example pool can take 300 ms, and a test file asks for the same ones again and again.
// HiGHS answers a model the same way every time, so each distinct one is solved once per file.
const solved = new Map<string, ReturnType<typeof highs.solve>>();
function solveModel(lp: string, options: Parameters<typeof highs.solve>[1]) {
  const key = JSON.stringify(options) + lp;
  const output = solved.get(key) ?? highs.solve(lp, options);
  solved.set(key, output);
  return output;
}

/** Stands in for the solver worker, running the repo's solver when the test says so. */
export class SolvingWorker {
  static last: SolvingWorker | null = null;
  /** Every worker since the page was reset, oldest first. */
  static all: SolvingWorker[] = [];
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: ErrorEvent) => void) | null = null;
  terminated = false;
  input: { players: Player[]; requestId: string; contest?: ContestId } | null = null;
  constructor() { SolvingWorker.last = this; SolvingWorker.all.push(this); }
  postMessage(input: { players: Player[]; requestId: string; contest?: ContestId }) { this.input = input; }
  terminate() { this.terminated = true; }
  finish() {
    const { players, requestId, contest: id = "nba" } = this.input!;
    const contest = CONTESTS[id];
    const outcome = solveLineup(players, (lp) => solveModel(lp, { output_flag: false, presolve: "on", ...contest.highs }), console.warn, contest);
    act(() => this.onmessage?.({ data: { requestId, ...outcome } } as MessageEvent));
  }
}

const roots: { unmount: () => void }[] = [];

/** Unmounts the last app, whose window shortcuts would otherwise answer the next test's keys. */
export function resetPage() {
  act(() => roots.splice(0).forEach((root) => root.unmount()));
  vi.resetModules();
  localStorage.clear();
  SolvingWorker.last = null;
  SolvingWorker.all = [];
  vi.stubGlobal("Worker", SolvingWorker as unknown as typeof Worker);
  document.body.innerHTML = '<div id="root"></div>';
}

/** Starts the whole app; `/api/snapshot` answers with `snapshot`, or 404 without one. */
export async function startApp(snapshot?: unknown) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (snapshot && url === "/api/snapshot" ? Response.json(snapshot) : new Response("", { status: 404 }))));
  vi.doMock("react-dom/client", async () => {
    const actual = await vi.importActual<typeof import("react-dom/client")>("react-dom/client");
    return { createRoot: (element: Element) => { const root = actual.createRoot(element); roots.push(root); return root; } };
  });
  await act(async () => { await import("./main"); await new Promise((resolve) => setTimeout(resolve, 20)); });
}

export const onPhone = () => vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 700px)", addEventListener: () => {}, removeEventListener: () => {} }));

/** A window 1100px wide or wider until `narrow()` or `widen()` says otherwise. */
export function onWide() {
  let wide = true;
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", (query: string) => ({
    get matches() { return wide && query === "(min-width: 1100px)"; },
    addEventListener: (_: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
  }));
  const set = (next: boolean) => act(async () => { wide = next; listeners.forEach((listener) => listener()); });
  return { narrow: () => set(false), widen: () => set(true) };
}

/** The tables standing in for data on its way, which screen readers don't get. */
export const skeletonTables = () => screen.queryAllByRole("table", { hidden: true }).filter((table) => table.getAttribute("aria-hidden") === "true");
/** The first cell of each row of the first of them: a lineup's slot names. */
export const skeletonSlots = () => {
  const [table] = skeletonTables();
  return table ? within(table).getAllByRole("row", { hidden: true }).slice(1)
    .map((row) => within(row).getAllByRole("cell", { hidden: true })[0]!.textContent) : [];
};
/** The heading of an empty Mine: the only second-level heading a lineup page with a file has. */
export const emptyMine = () => screen.queryByRole("heading", { level: 2 });
/** The visible note that a lineup is being built, not the announcements beside it. */
export const buildingNote = () => screen.queryByText(/your lineup…$/i, { ignore: '[role="status"]' });

export const click = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
/** "Lineup" and "Players" also name choices in slate details, so a tab is picked from its own switch. */
export const tab = (name: "Lineup" | "Players") => act(async () => { fireEvent.click(within(screen.getByRole("group", { name: "NBA view" })).getByRole("button", { name })); });
export const press = (key: string, init: KeyboardEventInit = {}) => act(async () => { fireEvent.keyDown(document.body, { key, ...init }); });
export const projection = (name: string) => screen.getByRole<HTMLInputElement>("textbox", { name: `Projection for ${name}` });
export const type = (element: Element, value: string) => act(async () => { fireEvent.change(element, { target: { value } }); });

export const lineupNames = (which: "Built-in" | "Mine") => within(screen.getByRole("table", { name: `${which} lineup` }))
  .getAllByRole("button", { name: /^Edit / }).map((button) => button.getAttribute("aria-label")!.slice(5));
export const playerNames = () => within(screen.getByRole("table", { name: "Players" }))
  .getAllByRole("button", { name: /^Edit / }).map((button) => button.getAttribute("aria-label")!.slice(5));
/** The total on the tab of the lineup shown. */
export const points = () => screen.getByRole("group", { name: "Lineup shown" }).querySelector('[aria-pressed="true"] b')!.textContent;
/** Everything a lineup tab says: its name, its total and Mine's difference. */
export const lineupTab = (which: "Built-in" | "Mine") => within(screen.getByRole("group", { name: "Lineup shown" })).getByRole("button", { name: which }).textContent;
export const changeBar = () => screen.queryByRole("group", { name: "Changes" })?.textContent ?? "";
export const pressed = (group: string) => {
  const button = within(screen.getByRole("group", { name: group })).getAllByRole("button").find((button) => button.getAttribute("aria-pressed") === "true")!;
  return button.getAttribute("aria-label") ?? button.textContent;
};
