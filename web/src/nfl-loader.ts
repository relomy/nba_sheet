import { NFL_ROUTES, parseNflFile, type NflFile, type NflSource } from "./nfl";

/** What an NFL route yielded: a file, nothing uploaded yet (404), a failure, or (dev server only) example data. */
export type PublishedNfl =
  | { status: "loaded"; file: NflFile }
  | { status: "example"; file: NflFile }
  | { status: "unpublished" }
  | { status: "failed"; notice: string };

const UNREACHABLE = "Couldn't load the NFL projections.";

/** What to tell the user about a failed request: the connection, or why the published file can't be read. */
export function failureText(notice: string): string {
  if (notice === UNREACHABLE) return "Check your connection, then try again.";
  // The parser's own words go to the console only.
  return notice.startsWith("This NFL file is not in a format") ? "The published file is a version this page can't read. Expected version 1." : "The published file can't be read.";
}

function failed(cause: unknown, notice: string): PublishedNfl {
  console.error("NFL_LOAD_FAILED", cause);
  return { status: "failed", notice };
}

/** The example data exists only on the dev server: the deployed build drops this branch and the fixtures with it. */
async function devExample(source: NflSource): Promise<PublishedNfl> {
  if (!import.meta.env.DEV) return { status: "unpublished" };
  const examples: Record<NflSource, () => Promise<{ default: unknown }>> = {
    main: () => import("../fixtures/synthetic-nfl-main.json"),
    mini: () => import("../fixtures/synthetic-nfl-mini.json"),
    showdown: () => import("../fixtures/synthetic-nfl-showdown.json"),
  };
  const example = await examples[source]();
  return { status: "example", file: parseNflFile(example.default, source) };
}

export async function fetchNfl(source: NflSource, timeoutMs = 10_000): Promise<PublishedNfl> {
  let body: unknown;
  try {
    const response = await fetch(NFL_ROUTES[source], { signal: AbortSignal.timeout(timeoutMs) });
    if (response.status === 404) return await devExample(source);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    body = await response.json();
  } catch (caught) {
    // A body that is not JSON arrived, so the connection is not what to check.
    return failed(caught, (caught as Error).name === "SyntaxError" ? (caught as Error).message : UNREACHABLE);
  }
  try {
    return { status: "loaded", file: parseNflFile(body, source) };
  } catch (caught) {
    return failed(caught, caught instanceof Error ? caught.message : "Could not read the NFL projections.");
  }
}
