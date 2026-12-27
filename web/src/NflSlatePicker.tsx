import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { nflSlates, type NflPlayer } from "./nfl";
import { gameName, gameStarted, listedMinis, MAIN_KEY, miniKey, showdownKey, slateStart } from "./nfl-lineup";
import type { PublishedNfl } from "./nfl-loader";
import { startText } from "./nba";
import { fileOf, type NflResults } from "./useNflFiles";
import "./slate-menu.css";

type Entry = { key: string; name: string; start: string; off?: boolean };

/** The games not yet started first, then the started ones; each group keeps its order. */
const gamesByStart = (games: string[], players: NflPlayer[], now: number): string[] =>
  [...games.filter((game) => !gameStarted(game, players, now)), ...games.filter((game) => gameStarted(game, players, now))];

/**
 * The other slates to list: those whose last game has not kicked off, and the one on screen, which stays until another
 * is chosen. In order of first known kickoff, then name; a slate with no known kickoff is last.
 */
function otherSlates(value: string, mini: PublishedNfl | undefined, now: number): string[] {
  const file = fileOf(mini);
  const names = new Set(file ? listedMinis(file.players, now) : []);
  if (value.startsWith(miniKey(""))) names.add(value.slice(miniKey("").length));
  const start = (name: string) => Date.parse(slateStart(miniKey(name), file?.players ?? []) ?? "") || Number.MAX_SAFE_INTEGER;
  return [...names].sort((a, b) => start(a) - start(b) || a.localeCompare(b));
}

function classic(value: string, results: NflResults, now: number): Entry[] {
  const entry = (key: string, name: string, players: NflPlayer[] = []): Entry => ({ key, name, start: startText(slateStart(key, players), now) });
  return [
    entry(MAIN_KEY, "Main slate", fileOf(results.main)?.players),
    ...otherSlates(value, results.mini, now).map((name) => entry(miniKey(name), name, fileOf(results.mini)?.players)),
  ];
}

function showdowns(value: string, result: PublishedNfl | undefined, now: number): Entry[] {
  const players = fileOf(result)?.players ?? [];
  const games = gamesByStart(nflSlates(players), players, now);
  // The chosen game while its file is missing, so the menu still shows what was chosen.
  const chosen = value.startsWith(showdownKey("")) ? [value.slice(showdownKey("").length)] : [];
  return (games.length ? games : chosen).map((game) => {
    const off = gameStarted(game, players, now);
    return { key: showdownKey(game), name: gameName(game, players), start: off ? "Started" : startText(slateStart(showdownKey(game), players), now), off };
  });
}

type Props = { value: string; results: NflResults; now: number; onChange: (key: string) => void; onRetry: () => void;
  /** The button that opens the menu, for a message that offers another slate. */
  triggerRef?: React.RefObject<HTMLButtonElement | null> };

/** One menu for the Main slate, the other classic slates and every Showdown game. */
export function NflSlatePicker({ value, results, now, onChange, onRetry, triggerRef }: Props) {
  const [open, setOpen] = useState(false);
  const ownTrigger = useRef<HTMLButtonElement>(null);
  const trigger = triggerRef ?? ownTrigger;
  const sheet = useRef<HTMLDivElement>(null);
  const groups: [string, Entry[]][] = [["Classic", classic(value, results, now)], ["Showdown", showdowns(value, results.showdown, now)]];
  const current = groups.flatMap(([, entries]) => entries).find((entry) => entry.key === value);
  const name = current?.name ?? "Main slate";
  const showdown = results.showdown;

  useEffect(() => {
    if (open) (sheet.current?.querySelector<HTMLElement>('[aria-pressed="true"]') ?? sheet.current?.querySelector("button"))?.focus({ preventScroll: true });
  }, [open]);
  const close = () => { setOpen(false); trigger.current?.focus({ preventScroll: true }); };
  const choose = (key: string) => { close(); if (key !== value) onChange(key); };
  const retry = () => { sheet.current?.focus(); onRetry(); };

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "Escape") { event.preventDefault(); close(); return; }
    if (event.key !== "Tab") return;
    const buttons = [...sheet.current!.querySelectorAll("button")];
    const edge = event.shiftKey ? buttons[0] : buttons.at(-1);
    if (document.activeElement !== edge && document.activeElement !== sheet.current) return;
    event.preventDefault();
    (event.shiftKey ? buttons.at(-1) : buttons[0])?.focus();
  };

  return <>
    <button ref={trigger} type="button" className="slate-button" value={value} aria-label={`Slate: ${name}`} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}>
      <b>{name}</b><ChevronDown size={15} strokeWidth={2.6} aria-hidden="true" />
    </button>
    {open && <div className="slate-scrim" onClick={(event) => { if (event.target === event.currentTarget) close(); }} onKeyDown={onKeyDown}>
      <div ref={sheet} className="slate-sheet" role="dialog" aria-modal="true" aria-label="Slate" tabIndex={-1}>
        {groups.map(([heading, entries]) => <div key={heading} role="group" aria-label={heading}>
          <h2 aria-hidden="true">{heading}</h2>
          {entries.map((entry) => <button key={entry.key} type="button" data-slate={entry.key} className={entry.off ? "off" : undefined}
            aria-pressed={entry.key === value} onClick={() => choose(entry.key)}>{entry.name}<span>{entry.start}</span></button>)}
          {heading === "Showdown" && <>
            {!showdown && <p role="status">Loading games…</p>}
            {showdown?.status === "failed" && <p><span role="status">Couldn't load the other games</span><button type="button" onClick={retry}>Retry</button></p>}
            {(showdown?.status === "unpublished" || (fileOf(showdown) && entries.length === 0)) && <p role="status">No games uploaded</p>}
          </>}
        </div>)}
      </div>
    </div>}
  </>;
}
