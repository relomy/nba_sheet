import { nflSlates, type NflFile } from "./nfl";
import { MAIN_KEY, nflPool, nflSlate, showdownKey, type NflSlate } from "./nfl-lineup";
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

export const slateKeys = (file: NflFile): string[] => (file.source === "main" ? [MAIN_KEY] : nflSlates(file.players).map(showdownKey));

/** The slate on screen: the chosen one, unless its file arrived without it. */
export function currentSlate(chosen: string, results: NflResults): string {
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
