import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";

export const syntheticSlate = parseSnapshot(syntheticExample);

/** What `/api/snapshot` yielded: a snapshot, nothing uploaded yet (404), or a failure to tell the user about. */
export type PublishedSnapshot =
  | { status: "loaded"; snapshot: SlateSnapshot }
  | { status: "unpublished" }
  | { status: "failed"; notice: string };

function failed(cause: unknown, notice: string): PublishedSnapshot {
  console.error("SNAPSHOT_LOAD_FAILED", cause);
  return { status: "failed", notice };
}

export async function fetchSnapshot(timeoutMs = 10_000): Promise<PublishedSnapshot> {
  let body: unknown;
  try {
    // A hung request must not swap the page long after it was opened.
    const response = await fetch("/api/snapshot", { signal: AbortSignal.timeout(timeoutMs) });
    if (response.status === 404) return { status: "unpublished" };
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    body = await response.json();
  } catch (caught) {
    return failed(caught, "Couldn't load the latest snapshot; showing the example.");
  }
  try {
    return { status: "loaded", snapshot: parseSnapshot(body) };
  } catch (caught) {
    return failed(caught, caught instanceof Error ? caught.message : "Could not read this snapshot.");
  }
}
