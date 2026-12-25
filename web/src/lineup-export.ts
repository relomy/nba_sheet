import type { LineupPick } from "./model";
import { clipboardText, csvText } from "./nba";

const CLIPBOARD_BLOCKED = "Clipboard access was blocked. Use Export CSV to save the lineup.";

/** Copies the lineup and says what happened. */
export async function copyLineup(picks: LineupPick[], mine: boolean): Promise<string> {
  try {
    await navigator.clipboard.writeText(clipboardText(picks));
    return mine ? "Copied your lineup (Mine)." : "Copied the built-in lineup.";
  } catch {
    return CLIPBOARD_BLOCKED;
  }
}

export function downloadLineup(picks: LineupPick[], filename: string) {
  const url = URL.createObjectURL(new Blob([csvText(picks)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.click();
  URL.revokeObjectURL(url);
}
