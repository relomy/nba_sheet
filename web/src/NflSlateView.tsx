import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CONTESTS, slotNames } from "./contests";
import type { LineupPick } from "./model";
import { gameLabel, nflPool, showdownKey, type NflSlate } from "./nfl-lineup";
import { LineupLayout, markedIds, type Viewing } from "./LineupLayout";
import { Say } from "./Say";
import { ChangeRow } from "./Dock";
import { ThemeFoot } from "./AppHeader";
import { copyLineup, downloadLineup, NO_COPY } from "./lineup-export";
import { NflRoster, nflShare } from "./NflRoster";
import { NflSlateDetails } from "./NflSlateDetails";
import { projectionsText, type Freshness } from "./etr-freshness";
import { NflTable, NO_FILTERS, type NflFilters } from "./NflTable";
import type { Tab } from "./OpenOn";
import { Sides } from "./Sides";
import { useOpenRow } from "./useOpenRow";
import { useSolveView } from "./useSolveView";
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
  /** Whether the lineup and players sit side by side. */
  wide: boolean;
  tab: Tab;
  onTab: (tab: Tab) => void;
  fresh: Freshness;
  /** The heading line asked for Slate details. */
  asked: boolean;
  onAsked: () => void;
  example: boolean;
  /** Where the change bar goes. */
  dock: HTMLElement | null;
  /** Reports whether there is anything here that newer data would lose. */
  onChanged: (changed: boolean) => void;
};

const heldOf = (slate: NflSlate) => ({ slate, pool: slate.problem ? null : nflPool(slate) });

/** One slate's lineup and players. It stays mounted once visited, so each keeps its own. */
export function NflSlateView({ slate, visible, active, wide, tab, onTab, fresh, asked, onAsked, example, dock, onChanged }: Props) {
  // Held, so a republished file with the same rows changes nothing here.
  const [held, setHeld] = useState(() => heldOf(slate));
  const [viewing, setViewing] = useState<Viewing>("builtin");
  const [filters, setFilters] = useState<NflFilters>(NO_FILTERS);
  const { open, setOpen, editorOf } = useOpenRow(wide, onTab);
  const [copied, setCopied] = useState(NO_COPY);
  const [detailsOpen, setDetailsOpen] = useState(false);
  /** Keys the players table, so a reset rebuilds its row order. */
  const [resets, setResets] = useState(0);
  // New rows drop everything that was about the old ones; search, filters and sort stay.
  if (held.slate.version !== slate.version) {
    setHeld(heldOf(slate));
    // A team belongs to the rows it was picked from, as on the NBA page.
    setFilters({ ...filters, team: "All" });
    setViewing("builtin"); setOpen(null); setCopied(NO_COPY);
  }
  // Leaving a slate closes what was open in it.
  if (!visible && (open !== null || copied !== NO_COPY)) { setOpen(null); setCopied(NO_COPY); }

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
      setViewing("mine"); setOpen(null); setCopied(NO_COPY);
      if (!shown.current.visible) return;
      onTab("lineup");
      if (shown.current.active) document.documentElement.scrollTop = 0;
      focusNext.current = '[aria-label="Lineup shown"] button:last-child';
    },
  });
  const { mine, comparison, changeBar, solving, hasChanges, cancel } = session;
  const solveView = useSolveView(session, tab, (place) => { setViewing(place.viewing); if (shown.current.visible) onTab(place.tab); });
  /** Where focus goes when the control in use is about to disappear. A wide screen has no page tabs. */
  const home = wide ? '[aria-label="Lineup shown"] [aria-pressed="true"]' : '[aria-label="NFL view"] [aria-pressed="true"]';
  const changed = hasChanges || mine !== null;
  useEffect(() => { onChanged(changed); }, [changed]);
  useEffect(() => () => onChanged(false), []);

  // A message was about the pool as it was.
  const edit = <A extends unknown[]>(action: (...args: A) => void) => (...args: A) => { setCopied(NO_COPY); action(...args); };
  const actions: PlayerActions = {
    project: edit(session.actions.project),
    lock: edit(session.actions.lock),
    exclude: edit(session.actions.exclude),
    captain: edit(session.actions.captain),
    undo: edit((id: string) => { focusNext.current = '[data-focus="lock"]'; session.actions.undo(id); }),
  };
  const reset = () => {
    solveView.reset();
    session.reset();
    setCopied(NO_COPY); setResets((count) => count + 1);
    focusNext.current = home;
  };
  const solve = () => {
    if (!held.pool) return;
    setCopied(NO_COPY); setOpen(null);
    solveView.start({ tab, viewing });
    document.documentElement.scrollTop = 0;
    session.optimize();
  };

  useLineupShortcuts({
    enabled: visible && active,
    onSearch: () => {
      if (wide || tab === "players") searchRef.current?.focus();
      else { focusNext.current = "search"; onTab("players"); }
    },
    onSolve: () => { if (solving) cancel(); else solve(); },
  });

  const inMine = viewing === "mine" && mine !== null;
  const lineupIds = markedIds(viewing, mine, session.builtIn, wide || tab === "lineup");
  // A slate no lineup can be built from still has players to chart.
  const published = useMemo(() => new Map(held.slate.players.map((player) => [player.id, player])), [held.slate]);
  const { chart, leftOut, above } = usePriceChart({
    players: held.pool ? session.players : held.slate.players, source: held.pool ? session.source : published,
    lineup: lineupIds, byPosition: held.slate.contest === "nfl-main", solving, editable: held.pool !== null,
    rootRef, wide, tab, onTab: (next) => { onTab(next); setCopied(NO_COPY); }, onOpen: setOpen,
    onClearFilters: () => setFilters({ ...NO_FILTERS, sort: filters.sort }),
  });

  const sport = useMemo(() => nflShare(held.slate), [held.slate]);
  const showDetails = visible && asked;
  // Slate details are with the lineup, which a narrow page may not be showing.
  useEffect(() => {
    if (!showDetails) return;
    setDetailsOpen(true);
    onTab("lineup");
  }, [showDetails]);

  if (!visible) return null;

  const announcement = solving ? "Optimizing your lineup…" : changeBar ? changeBar.text : inMine ? `Your lineup is ready. ${comparison}` : "";
  const exportName = (picksMine: boolean) => `${picksMine ? "my" : "recommended"}-nfl-${(held.slate.contest === "nfl-showdown" ? gameLabel(held.slate.key.slice(showdownKey("").length)) : held.slate.label).replace(/[^A-Za-z0-9]+/g, "-")}-lineup.csv`;
  const seePlayers = () => onTab("players");
  const choosePlayers = !wide && <button type="button" onClick={seePlayers}>Choose players</button>;
  const noBuiltIn = builtIn.failure && (builtIn.retry
    ? <Say bare title="The lineup couldn't be built" body={builtIn.failure}>
      <button type="button" className="say-main" onClick={builtIn.retry}>Try again</button>{choosePlayers}
    </Say>
    : <Say bare title="A lineup can't be built" body={builtIn.failure}>{choosePlayers}</Say>);
  const details = <NflSlateDetails leftOut={leftOut} slate={held.slate} fresh={fresh} asked={asked && (wide || tab === "lineup")} onAsked={onAsked} example={example} open={detailsOpen} onToggle={setDetailsOpen} />;

  const players = () => <NflTable key={resets} slate={held.slate} session={held.pool && session} wide={wide}
    lineupIds={lineupIds} chart={chart} above={above}
    lineupLabel={inMine ? "In your lineup" : "In built-in lineup"}
    filters={filters} onFilters={setFilters} editor={editorOf("players", actions)} searchRef={searchRef} />;
  const lineup = () => held.slate.problem
    ? <div className="lineup-page">{!wide && chart()}
      <Say bare title="A lineup can't be built" body={held.slate.problem}>{!wide && <button type="button" className="say-main" onClick={seePlayers}>See players</button>}</Say>
      <div className="line-foot">{details}<ThemeFoot /></div>
    </div>
    : <LineupLayout session={session} viewing={viewing} slots={slotNames(CONTESTS[held.slate.contest])}
      onViewing={(next) => { solveView.forget(); setViewing(next); setOpen(null); setCopied(NO_COPY); }}
      onReset={changeBar || solving ? null : reset}
      salaryCap={CONTESTS[held.slate.contest].cap} noBuiltIn={noBuiltIn}
      building={builtIn.building} failed={builtIn.failure !== ""}
      roster={(picks: LineupPick[]) => <NflRoster slate={held.slate} picks={picks} session={session} mine={viewing === "mine"} editor={editorOf("lineup", actions)} />}
      onCopy={async (picks) => {
        const said = await copyLineup(picks, viewing === "mine");
        setCopied(said);
        return said.ok;
      }}
      onExport={(picks) => downloadLineup(picks, exportName(viewing === "mine"))}
      sport={sport}
      // The example's times are made up.
      projections={example ? undefined : projectionsText(fresh)}
      onShared={setCopied}
      copied={copied}
      chart={wide ? null : chart()}
      onChoosePlayers={wide ? null : seePlayers}
      details={details} />;

  return <div ref={rootRef}>
    <p className="sr-only" role="status">{announcement}</p>
    {wide ? <Sides left={lineup()} right={players()} /> : tab === "players" ? players() : lineup()}
    {!wide && tab === "players" && <ThemeFoot />}
    {active && dock && createPortal(<ChangeRow session={session} onReset={reset} onOptimize={solve} />, dock)}
  </div>;
}
