import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import { refusal, type FailureReason } from "./load-failure";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";

/** What `/api/snapshot` yielded: a snapshot, nothing uploaded yet (404), a failure, or (dev server only) the example. */
export type PublishedSnapshot =
  | { status: "loaded"; snapshot: SlateSnapshot }
  | { status: "example"; snapshot: SlateSnapshot }
  | { status: "unpublished" }
  | { status: "failed"; reason: FailureReason };

function failed(cause: unknown, reason: FailureReason): PublishedSnapshot {
  console.error("SNAPSHOT_LOAD_FAILED", cause);
  return { status: "failed", reason };
}

/** Only the dev server shows the example unasked: the deployed build drops this branch. */
function devExample(): PublishedSnapshot {
  if (!import.meta.env.DEV) return { status: "unpublished" };
  return { status: "example", snapshot: parseSnapshot(syntheticExample) };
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
    return failed(caught, (caught as Error).name === "SyntaxError" ? "unreadable" : "unreachable");
  }
  try {
    return { status: "loaded", snapshot: parseSnapshot(body) };
  } catch (caught) {
    return failed(caught, refusal(caught));
  }
}
