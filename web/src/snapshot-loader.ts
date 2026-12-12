import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";

export const syntheticSlate = parseSnapshot(syntheticExample);

/** The published snapshot, or the synthetic example when there is none; `error` is set only for a rejected snapshot. */
export async function fetchSnapshot(timeoutMs = 10_000): Promise<{ snapshot: SlateSnapshot; error: string }> {
  const fallback = { snapshot: syntheticSlate, error: "" };
  let body: unknown;
  try {
    // The app renders after this settles, so a request that hangs must not leave the page blank.
    const response = await fetch("/api/snapshot", { signal: AbortSignal.timeout(timeoutMs) });
    if (!response.ok) return fallback;
    body = await response.json();
  } catch {
    return fallback;
  }
  try {
    return { snapshot: parseSnapshot(body), error: "" };
  } catch (caught) {
    return { ...fallback, error: caught instanceof Error ? caught.message : "Could not read this snapshot." };
  }
}
