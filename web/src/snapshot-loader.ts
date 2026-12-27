import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";

/** What `/api/snapshot` yielded: a snapshot, nothing uploaded yet (404), a failure, or (dev server only) the example. */
export type PublishedSnapshot =
  | { status: "loaded"; snapshot: SlateSnapshot }
  | { status: "example"; snapshot: SlateSnapshot }
  | { status: "unpublished" }
  | { status: "failed"; notice: string };

function failed(cause: unknown, notice: string): PublishedSnapshot {
  console.error("SNAPSHOT_LOAD_FAILED", cause);
  return { status: "failed", notice };
}

/** Only the dev server shows the example unasked: the deployed build drops this branch. */
function devExample(): PublishedSnapshot {
  if (!import.meta.env.DEV) return { status: "unpublished" };
  return { status: "example", snapshot: parseSnapshot(syntheticExample) };
}

const UNREACHABLE = "Couldn't load the latest snapshot.";

/** What to tell the user about a failed request: the connection, or why the published file can't be read. */
export function failureText(notice: string): string {
  const reason = notice.slice(UNREACHABLE.length).trim();
  if (!reason) return "Check your connection, then try again.";
  // The parser's own words go to the console only.
  return reason.startsWith("Unsupported snapshot schema") ? "The published file is a version this page can't read. Expected version 1." : "The published file can't be read.";
}

export async function fetchSnapshot(timeoutMs = 10_000): Promise<PublishedSnapshot> {
  let body: unknown;
  try {
    // A hung request must not leave the page loading for ever.
    const response = await fetch("/api/snapshot", { signal: AbortSignal.timeout(timeoutMs) });
    if (response.status === 404) return devExample();
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    body = await response.json();
  } catch (caught) {
    // A body that is not JSON arrived, so the connection is not what to check.
    return failed(caught, (caught as Error).name === "SyntaxError" ? `${UNREACHABLE} ${(caught as Error).message}` : UNREACHABLE);
  }
  try {
    return { status: "loaded", snapshot: parseSnapshot(body) };
  } catch (caught) {
    return failed(caught, caught instanceof Error ? `${UNREACHABLE} ${caught.message}` : UNREACHABLE);
  }
}
