import type { LineupPick } from "./model";
import { clipboardText, csvText } from "./nba";

const CLIPBOARD_BLOCKED = "Clipboard access was blocked. Use Export CSV to save the lineup.";

/** How a copy went, and what to say about it. */
export type CopyResult = { ok: boolean; message: string };
/** Before any copy, and after what was said has gone stale. */
export const NO_COPY: CopyResult = { ok: false, message: "" };

/** Copies the lineup and says what happened. */
export async function copyLineup(picks: LineupPick[], mine: boolean): Promise<CopyResult> {
  try {
    await navigator.clipboard.writeText(clipboardText(picks));
    return { ok: true, message: mine ? "Copied your lineup (Mine)." : "Copied the built-in lineup." };
  } catch {
    return { ok: false, message: CLIPBOARD_BLOCKED };
  }
}

export const downloadLineup = (picks: LineupPick[], filename: string) =>
  download(new Blob([csvText(picks)], { type: "text/csv;charset=utf-8" }), filename);

/** Some browsers are still reading the file after the click returns. */
const KEEP_MS = 40_000;

export function download(file: Blob, filename: string) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), KEEP_MS);
}
