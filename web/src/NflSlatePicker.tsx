import { nflSlates, type NflPlayer } from "./nfl";
import { firstKickoff, gameLabel, gameStarted, listedMinis, MAIN_KEY, miniKey, showdownKey } from "./nfl-lineup";
import type { PublishedNfl } from "./nfl-loader";
import { fileOf } from "./useNflFiles";
import { usePhone } from "./table-parts";

/** The games not yet started first, then the started ones; each group keeps its order. */
const gamesByStart = (games: string[], players: NflPlayer[], now: number): string[] =>
  [...games.filter((game) => !gameStarted(game, players, now)), ...games.filter((game) => gameStarted(game, players, now))];

/**
 * The other slates to list: those whose last game has not kicked off, and the one on screen, which stays until another
 * is chosen. In order of first known kickoff, then name; a slate with no known kickoff is last. The group is left out
 * when there are none.
 */
function otherSlates(value: string, mini: PublishedNfl | undefined, now: number): string[] {
  const file = fileOf(mini);
  const names = new Set(file ? listedMinis(file.players, now) : []);
  if (value.startsWith(miniKey(""))) names.add(value.slice(miniKey("").length));
  const start = (name: string) => firstKickoff(name, file?.players ?? []) ?? Number.MAX_SAFE_INTEGER;
  return [...names].sort((a, b) => start(a) - start(b) || a.localeCompare(b));
}

/** One menu for the Main slate, the other classic slates and every Showdown game. */
export function NflSlatePicker({ value, mini, showdown, now, onChange }: { value: string; mini: PublishedNfl | undefined; showdown: PublishedNfl | undefined; now: number; onChange: (key: string) => void }) {
  const file = fileOf(showdown);
  const others = otherSlates(value, mini, now);
  const phone = usePhone();
  const games = file ? gamesByStart(nflSlates(file.players), file.players, now) : [];
  const chosen = value.startsWith(showdownKey("")) ? value.slice(showdownKey("").length) : null;
  return <select className="sheet-select nfl-slate-pick" aria-label="Slate" value={value} onChange={(event) => onChange(event.target.value)}>
    <option value={MAIN_KEY}>Main slate</option>
    {others.length > 0 && <optgroup label="Other slates">
      {others.map((name) => <option key={name} value={miniKey(name)}>{name}</option>)}
    </optgroup>}
    <optgroup label="Showdown">
      {games.map((game) => <option key={game} value={showdownKey(game)}>{gameLabel(game, file?.players, { now, phone })}</option>)}
      {/* The chosen game while its file is missing, so the menu still shows what was chosen. */}
      {games.length === 0 && chosen !== null && <option value={value}>{gameLabel(chosen, file?.players, { now, phone })}</option>}
      {showdown?.status === "failed" && chosen === null && <option value="showdown">Couldn't load games</option>}
      {!showdown && chosen === null && <option disabled>Loading games…</option>}
      {(showdown?.status === "unpublished" || (file && games.length === 0)) && <option disabled>No games uploaded</option>}
    </optgroup>
  </select>;
}
