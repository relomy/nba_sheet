import { nflSlates, type NflPlayer } from "./nfl";
import { gameLabel, gameStarted, MAIN_KEY, showdownKey } from "./nfl-lineup";
import type { PublishedNfl } from "./nfl-loader";
import { fileOf } from "./useNflFiles";
import { usePhone } from "./table-parts";

/** The games not yet started first, then the started ones; each group keeps its order. */
export const gamesByStart = (games: string[], players: NflPlayer[], now: number): string[] =>
  [...games.filter((game) => !gameStarted(game, players, now)), ...games.filter((game) => gameStarted(game, players, now))];

/** One menu for the Main slate and every Showdown game. */
export function NflSlatePicker({ value, showdown, now, onChange }: { value: string; showdown: PublishedNfl | undefined; now: number; onChange: (key: string) => void }) {
  const file = fileOf(showdown);
  const phone = usePhone();
  const games = file ? gamesByStart(nflSlates(file.players), file.players, now) : [];
  const chosen = value.startsWith(showdownKey("")) ? value.slice(showdownKey("").length) : null;
  return <select className="sheet-select nfl-slate-pick" aria-label="Slate" value={value} onChange={(event) => onChange(event.target.value)}>
    <option value={MAIN_KEY}>Main slate</option>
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
