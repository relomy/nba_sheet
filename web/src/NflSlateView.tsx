import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CONTESTS, slotNames } from "./contests";
import type { LineupPick } from "./model";
import { gameLabel, nflPool, showdownKey, type NflSlate } from "./nfl-lineup";
import { LineupLayout, type Viewing } from "./LineupLayout";
import { Say } from "./Say";
import { ChangeRow } from "./Dock";
import { ThemeFoot } from "./AppHeader";
import { copyLineup, downloadLineup } from "./lineup-export";
import { NflRoster } from "./NflRoster";
import { NflSlateDetails, type NflStamp } from "./NflSlateDetails";
import { NflTable, NO_FILTERS, type NflFilters } from "./NflTable";
import type { Tab } from "./OpenOn";
import type { RowEditor } from "./PlayerPanel";
import { useBuiltIn } from "./useBuiltIn";
import { useLineup, type PlayerActions } from "./useLineupSession";
import { useLineupShortcuts } from "./useLineupShortcuts";
import { usePriceChart } from "./usePriceChart";

type Props = {
  slate: NflSlate;
  /** Whether this is the chosen slate. A hidden one keeps its edits, Mine and any running solve. */
  visible: boolean;
  /** Whether NFL is the sport on screen. */
  active: boolean;
  phone: boolean;
  tab: Tab;
  onTab: (tab: Tab) => void;
  stamp: NflStamp;
  example: boolean;
  /** Where the change bar goes. */
  dock: HTMLElement | null;
  /** Reports whether there is anything here that newer data would lose. */
  onChanged: (changed: boolean) => void;
};

const heldOf = (slate: NflSlate) => ({ slate, pool: slate.problem ? null : nflPool(slate) });

/** One slate's lineup and players. It stays mounted once visited, so each keeps its own. */
export function NflSlateView({ slate, visible, active, phone, tab, onTab, stamp, example, dock, onChanged }: Props) {
  // Held, so a republished file with the same rows changes nothing here.
  const [held, setHeld] = useState(() => heldOf(slate));
  const [viewing, setViewing] = useState<Viewing>("builtin");
  const [filters, setFilters] = useState<NflFilters>(NO_FILTERS);
  const [open, setOpen] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [detailsOpen, setDetailsOpen] = useState(false);
  /** Keys the players table, so a reset rebuilds its row order. */
  const [resets, setResets] = useState(0);
  // New rows drop everything that was about the old ones; search, filters and sort stay.
  if (held.slate.version !== slate.version) {
    setHeld(heldOf(slate));
    // A team belongs to the rows it was picked from, as on the NBA page.
    setFilters({ ...filters, team: "All" });
    setViewing("builtin"); setOpen(null); setMessage("");
  }
  // Leaving a slate closes what was open in it.
  if (!visible && (open !== null || message !== "")) { setOpen(null); setMessage(""); }

  const rootRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    const target = focusNext.current;
    if (!target) return;
    focusNext.current = null;
    if (target === "search") searchRef.current?.focus();
    else (rootRef.current?.querySelector<HTMLElement>(target) ?? document.querySelector<HTMLElement>(target))?.focus({ preventScroll: true });
  });

  const builtIn = useBuiltIn(held.slate);
  // A solve can finish after the user has moved to another slate or sport, and must not move that page.
  const shown = useRef({ visible, active });
  shown.current = { visible, active };
  const session = useLineup(held.pool, builtIn.picks, {
    onSolved: () => {
      setViewing("mine"); setOpen(null); setMessage("");
      if (!shown.current.visible) return;
      onTab("lineup");
      if (shown.current.active) document.documentElement.scrollTop = 0;
      focusNext.current = '[aria-label="Lineup shown"] button:last-child';
    },
  });
  const { mine, comparison, changeBar, solving, hasChanges, cancel } = session;
  const changed = hasChanges || mine !== null;
  useEffect(() => { onChanged(changed); }, [changed]);
  useEffect(() => () => onChanged(false), []);

  // A message was about the pool as it was.
  const edit = <A extends unknown[]>(action: (...args: A) => void) => (...args: A) => { setMessage(""); action(...args); };
  const actions: PlayerActions = {
    project: edit(session.actions.project),
    lock: edit(session.actions.lock),
    exclude: edit(session.actions.exclude),
    captain: edit(session.actions.captain),
    undo: edit((id: string) => { focusNext.current = '[data-focus="lock"]'; session.actions.undo(id); }),
  };
  const editor: RowEditor = { open, onOpen: setOpen, actions };
  const reset = () => {
    session.reset();
    setMessage(""); setViewing("builtin"); setResets((count) => count + 1);
    focusNext.current = '[aria-label="NFL view"] [aria-pressed="true"]';
  };
  const solve = () => { setMessage(""); if (held.pool) session.optimize(); };

  useLineupShortcuts({
    enabled: visible && active,
    onSearch: () => {
      if (tab === "players") searchRef.current?.focus();
      else { focusNext.current = "search"; onTab("players"); }
    },
    onSolve: () => { if (solving) cancel(); else solve(); },
  });

  const inMine = viewing === "mine" && mine !== null;
  const inLineup = inMine ? mine : viewing === "mine" && tab === "lineup" ? [] : session.builtIn;
  const lineupIds = new Set(inLineup.map(({ player }) => player.id));
  // A slate no lineup can be built from still has players to chart.
  const published = useMemo(() => new Map(held.slate.players.map((player) => [player.id, player])), [held.slate]);
  const { chart, leftOut } = usePriceChart({
    players: held.pool ? session.players : held.slate.players, source: held.pool ? session.source : published,
    lineup: lineupIds, byPosition: held.slate.contest === "nfl-main", solving, editable: held.pool !== null,
    rootRef, tab, onTab: (next) => { onTab(next); setMessage(""); }, onOpen: setOpen,
    onClearFilters: () => setFilters({ ...NO_FILTERS, sort: filters.sort }),
  });

  if (!visible) return null;

  const announcement = solving ? "Optimizing your lineup…" : changeBar ? changeBar.text : inMine ? `Your lineup is ready. ${comparison}` : "";
  const exportName = (picksMine: boolean) => `${picksMine ? "my" : "recommended"}-nfl-${(held.slate.contest === "nfl-showdown" ? gameLabel(held.slate.key.slice(showdownKey("").length)) : held.slate.label).replace(/[^A-Za-z0-9]+/g, "-")}-lineup.csv`;
  const choosePlayers = <button type="button" onClick={() => onTab("players")}>Choose players</button>;
  const noBuiltIn = builtIn.failure && (builtIn.retry
    ? <Say bare title="The lineup couldn't be built" body={builtIn.failure}>
      <button type="button" className="say-main" onClick={builtIn.retry}>Try again</button>{choosePlayers}
    </Say>
    : <Say bare title="A lineup can't be built" body={builtIn.failure}>{choosePlayers}</Say>);

  return <div ref={rootRef}>
    <p className="sr-only" role="status">{announcement}</p>
    {tab === "players"
      ? <NflTable key={resets} slate={held.slate} session={held.pool && session} phone={phone}
        lineupIds={lineupIds} chart={chart}
        lineupLabel={inMine ? "In your lineup" : "In built-in lineup"}
        filters={filters} onFilters={setFilters} editor={editor} searchRef={searchRef} />
      : held.slate.problem
        ? <div className="lineup-page">{chart()}<Say bare title="A lineup can't be built" body={held.slate.problem}>
          <button type="button" className="say-main" onClick={() => onTab("players")}>See players</button></Say></div>
        : <LineupLayout session={session} viewing={viewing} slots={slotNames(CONTESTS[held.slate.contest])}
          onViewing={(next) => { setViewing(next); setOpen(null); setMessage(""); }}
          onReset={changeBar || solving ? null : reset}
          salaryCap={CONTESTS[held.slate.contest].cap} noBuiltIn={noBuiltIn}
          building={builtIn.building} failed={builtIn.failure !== ""}
          roster={(picks: LineupPick[]) => <NflRoster slate={held.slate} picks={picks} session={session} mine={viewing === "mine"} editor={editor} />}
          onCopy={async (picks) => {
            const said = await copyLineup(picks, viewing === "mine");
            setMessage(said);
            return said.startsWith("Copied");
          }}
          onExport={(picks) => downloadLineup(picks, exportName(viewing === "mine"))}
          message={message}
          chart={chart()}
          onChoosePlayers={() => onTab("players")}
          details={<NflSlateDetails leftOut={leftOut} slate={held.slate} stamp={stamp} example={example} open={detailsOpen} onToggle={setDetailsOpen} />} />}
    {(tab === "players" || held.slate.problem) && <ThemeFoot />}
    {active && dock && createPortal(<ChangeRow session={session} onReset={reset} onOptimize={solve} />, dock)}
  </div>;
}
