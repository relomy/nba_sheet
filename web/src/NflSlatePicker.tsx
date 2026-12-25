import { nflSlates } from "./nfl";
import { gameLabel, MAIN_KEY, showdownKey } from "./nfl-lineup";
import type { PublishedNfl } from "./nfl-loader";
import { fileOf } from "./useNflFiles";

/** One menu for the Main slate and every Showdown game. */
export function NflSlatePicker({ value, showdown, onChange }: { value: string; showdown: PublishedNfl | undefined; onChange: (key: string) => void }) {
  const file = fileOf(showdown);
  const games = file ? nflSlates(file.players) : [];
  const chosen = value.startsWith(showdownKey("")) ? value.slice(showdownKey("").length) : null;
  return <select className="sheet-select nfl-slate-pick" aria-label="Slate" value={value} onChange={(event) => onChange(event.target.value)}>
    <option value={MAIN_KEY}>Main slate</option>
    <optgroup label="Showdown">
      {games.map((game) => <option key={game} value={showdownKey(game)}>{gameLabel(game, file?.players)}</option>)}
      {/* The chosen game while its file is missing, so the menu still shows what was chosen. */}
      {games.length === 0 && chosen !== null && <option value={value}>{gameLabel(chosen, file?.players)}</option>}
      {showdown?.status === "failed" && chosen === null && <option value="showdown">Couldn't load games</option>}
      {!showdown && chosen === null && <option disabled>Loading games…</option>}
      {(showdown?.status === "unpublished" || (file && games.length === 0)) && <option disabled>No games uploaded</option>}
    </optgroup>
  </select>;
}
