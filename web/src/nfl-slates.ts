import { nflSlates, type NflFile } from "./nfl";
import type { NflStamp } from "./NflSlateDetails";
import { listedMinis, MAIN_KEY, miniKey, nflPool, nflSlate, showdownKey, sourceOf, type NflSlate } from "./nfl-lineup";
import type { NflFiles } from "./newer-data";
import { isEdited } from "./nba";
import { fileOf, type NflResults } from "./useNflFiles";

const STORE = "nfl-slate";

/** The slate last chosen, Main until one has been. */
export function rememberedSlate(): string {
  try { return localStorage.getItem(STORE) ?? MAIN_KEY; } catch { return MAIN_KEY; }
}

export function rememberSlate(key: string) {
  // "showdown" alone is the way to a failed load's Retry, not a slate.
  if (key === "showdown") return;
  try { localStorage.setItem(STORE, key); } catch { /* The choice still holds for this visit. */ }
}

export const slateKeys = (file: NflFile): string[] =>
  (file.source === "main" ? [MAIN_KEY] : file.source === "mini" ? nflSlates(file.players).filter(Boolean).map(miniKey) : nflSlates(file.players).map(showdownKey));

/** A slate's own time: the file's, or that of the list its rows came from. */
export function slateStamp(file: NflFile, key: string): NflStamp {
  const name = key.slice(miniKey("").length);
  const time = sourceOf(key) === "mini" ? file.players.find((row) => row.slate === name && typeof row.updated_at === "string")?.updated_at : undefined;
  return { time: typeof time === "string" ? time : file.time, timeKind: file.timeKind };
}

/**
 * The slate on screen: the chosen one, unless its file arrived without it. An other slate also has to be listed at
 * `now`, except one already on screen (`visited`), which stays until the user moves on.
 */
export function currentSlate(chosen: string, results: NflResults, now: number, visited: readonly string[] = []): string {
  if (sourceOf(chosen) === "mini") {
    const mini = results.mini;
    if (!mini) return chosen;
    const file = fileOf(mini);
    return file && slateKeys(file).includes(chosen) && (visited.includes(chosen) || listedMinis(file.players, now).map(miniKey).includes(chosen)) ? chosen : MAIN_KEY;
  }
  const showdown = results.showdown;
  if (chosen === MAIN_KEY || !showdown || showdown.status === "failed") return chosen;
  const keys = fileOf(showdown) ? slateKeys(fileOf(showdown)!) : [];
  if (keys.includes(chosen)) return chosen;
  return chosen === "showdown" ? keys[0] ?? MAIN_KEY : MAIN_KEY;
}

function savedChanges(slate: NflSlate): boolean {
  if (slate.problem) return false;
  return nflPool(slate).restore().some((player, index) => player.locked || player.excluded || player.captain || isEdited(player, slate.players[index]));
}

/** Whether loading `offer` would leave behind anything the user did: a slate with changes whose rows differ. */
export function losesChanges(offer: NflFiles, results: NflResults, changed: ReadonlySet<string>): boolean {
  return Object.values(offer).some((next) => {
    const file = fileOf(results[next.source]);
    if (!file) return false;
    const later = slateKeys(next);
    return slateKeys(file).some((key) => {
      const slate = nflSlate(file, key);
      if (later.includes(key) && nflSlate(next, key).version === slate.version) return false;
      return changed.has(key) || savedChanges(slate);
    });
  });
}
