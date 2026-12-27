import { useEffect, useRef, useState } from "react";
import type { LineupPick } from "./model";
import { freshness, startText } from "./nba";
import { NbaLineup } from "./NbaLineup";
import { NbaPlayers, NO_FILTERS, type Filters } from "./NbaPlayers";
import { NbaSlateDetails } from "./NbaSlateDetails";
import { openingTab, TABS, type Tab } from "./OpenOn";
import { Loading, type Viewing } from "./LineupLayout";
import { copyLineup, downloadLineup } from "./lineup-export";
import { useLineupShortcuts } from "./useLineupShortcuts";
import { usePriceChart } from "./usePriceChart";
import type { RowEditor } from "./PlayerPanel";
import type { SlateSnapshot } from "./snapshot";
import type { PublishedSnapshot } from "./snapshot-loader";
import { InHeader, Segmented, ThemeFoot } from "./AppHeader";
import { useLineupSession, type PlayerActions } from "./useLineupSession";
import { usePhone } from "./table-parts";
import { ChangeRow, Dock, NewerNotice } from "./Dock";
import "./nba.css";

type Props = {
  snapshot: SlateSnapshot | null;
  /** How the request for the published snapshot ended; null while it is pending. */
  published: PublishedSnapshot | null;
  onRetry: () => void;
  onImport: () => void;
  onClear: () => void;
  onShowExample: () => void;
  error: string;
  onDismissError: () => void;
  /** Whether NBA is the sport on screen; its shortcuts are dead otherwise. */
  active: boolean;
  /** Whether the user picked this snapshot's file, which the heading says. */
  imported: boolean;
  /** A newer published snapshot than the one on screen. */
  newer: { offered: boolean; onLoad: () => void; onDismiss: () => void };
};

export function NbaView({ snapshot, published, onRetry, onImport, onClear, onShowExample, error, onDismissError, active, imported, newer }: Props) {
  const phone = usePhone();
  const [tab, setTab] = useState<Tab>(() => openingTab("NBA"));
  const [viewing, setViewing] = useState<Viewing>("builtin");
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [open, setOpen] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [detailsOpen, setDetailsOpen] = useState(false);
  /** Keys the players table, so a reset rebuilds its row order. */
  const [resets, setResets] = useState(0);
  const [shown, setShown] = useState(snapshot);
  // A new snapshot drops everything that was about the last one's players, even one that reuses its version.
  if (shown !== snapshot) {
    setShown(snapshot);
    setViewing("builtin"); setFilters(NO_FILTERS); setOpen(null); setMessage("");
  }

  const rootRef = useRef<HTMLElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  /** The control to focus after the next render, when the one in use is about to disappear. */
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    const target = focusNext.current;
    if (!target) return;
    focusNext.current = null;
    if (target === "search") searchRef.current?.focus();
    // The tabs are in the header, outside this view, when there is one.
    else (rootRef.current?.querySelector<HTMLElement>(target) ?? document.querySelector<HTMLElement>(target))?.focus({ preventScroll: true });
  });

  // A solve can finish after the user has moved to NFL, and must not scroll that page.
  const activeRef = useRef(active);
  activeRef.current = active;
  const session = useLineupSession(snapshot, {
    onSolved: () => {
      setViewing("mine"); setTab("lineup"); setOpen(null); setMessage("");
      if (activeRef.current) document.documentElement.scrollTop = 0;
      focusNext.current = '[aria-label="Lineup shown"] button:last-child';
    },
  });
  const { builtIn, mine, comparison, changeBar, solving, cancel } = session;

  // A message was about the pool as it was.
  const actions: PlayerActions = {
    ...session.actions,
    project: (id, projection) => { setMessage(""); session.actions.project(id, projection); },
    lock: (id) => { setMessage(""); session.actions.lock(id); },
    exclude: (id) => { setMessage(""); session.actions.exclude(id); },
    undo: (id) => {
      focusNext.current = '[data-focus="lock"]';
      setMessage("");
      session.actions.undo(id);
    },
  };
  const editor: RowEditor = { open, onOpen: setOpen, actions };
  const reset = () => {
    session.reset();
    setMessage(""); setViewing("builtin"); setResets((count) => count + 1);
    focusNext.current = '[aria-label="NBA view"] [aria-pressed="true"]';
  };
  const solve = () => { setMessage(""); session.optimize(); };
  const showTab = (next: Tab) => {
    setTab(next); setOpen(null); setMessage("");
  };

  useLineupShortcuts({
    enabled: active && snapshot !== null,
    onSearch: () => {
      if (tab === "players") searchRef.current?.focus();
      else { focusNext.current = "search"; showTab("players"); }
    },
    onSolve: () => { if (solving) cancel(); else solve(); },
  });

  const inLineup = viewing === "mine" && mine ? mine : viewing === "mine" && tab === "lineup" ? [] : builtIn;
  const lineupIds = new Set(inLineup.map(({ player }) => player.id));
  const { chart, leftOut } = usePriceChart({
    players: session.players, source: session.source, lineup: lineupIds, byPosition: false, solving,
    rootRef, tab, onTab: (next) => { setTab(next); setMessage(""); }, onOpen: setOpen,
    onClearFilters: () => setFilters({ ...NO_FILTERS, sort: filters.sort }),
  });

  const errorRef = useRef<HTMLDivElement>(null);
  // Import sits at the bottom of the page, so its failure has to come into view.
  useEffect(() => { if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" }); }, [error]);

  const synthetic = snapshot?.snapshotId.startsWith("synthetic-") ?? false;
  const age = snapshot && !synthetic ? freshness(snapshot.source.updatedAt, Date.now()) : null;
  const announcement = solving ? "Optimizing your lineup…" : changeBar ? changeBar.text : mine && viewing === "mine" ? `Your lineup is ready. ${comparison}` : "";

  const copy = async (picks: LineupPick[]) => {
    const said = await copyLineup(picks, viewing === "mine");
    setMessage(said);
    return said.startsWith("Copied");
  };

  const errorBox = error && <div className="nba-error" ref={errorRef}><span role="alert">{error}</span><button type="button" className="nba-link" onClick={onDismissError}>Dismiss</button></div>;

  /** The notice's buttons disappear with it. */
  const leaveNotice = () => { focusNext.current = '[aria-label="NBA view"] [aria-pressed="true"]'; };

  /** The sport's tabs and its line under the heading, which names the slate, its start and the data's age. */
  const header = (line: React.ReactNode) => <>
    <InHeader slot="tabs" active={active}><Segmented label="NBA view" options={TABS} value={tab} onChange={showTab} /></InHeader>
    <InHeader slot="line" active={active}><p className="sheet-fresh">{line}</p></InHeader>
  </>;

  if (!snapshot && !published) return <section className="nba-view sheet-view" aria-label="NBA lineups">
    {header(<b>Classic</b>)}
    <Loading text="Loading the latest lineup…" />
    <ThemeFoot />
  </section>;

  if (!snapshot) return <section className="nba-view sheet-view" aria-label="NBA lineups">
    {header(<b>Classic</b>)}
    {errorBox}
    <div className="nba-mine-empty">
      {published?.status === "failed"
        ? <strong role="alert">{published.notice}</strong>
        : <strong role="status">{published?.status === "unpublished" ? "Nothing has been published yet" : "No snapshot loaded"}</strong>}
      <p>Import a saved recommendation with its matching player pool to see the real pipeline output here.</p>
      {published?.status === "failed" && <button type="button" className="nba-wide" onClick={onRetry}>Retry</button>}
      <button type="button" className="nba-wide" onClick={onImport}>Import snapshot</button>
      <button type="button" className="nba-link" onClick={onShowExample}>Show example data</button>
    </div>
    <ThemeFoot />
  </section>;

  const tips = snapshot.players.flatMap(({ tipoff }) => tipoff ? [tipoff] : []).sort((x, y) => Date.parse(x) - Date.parse(y))[0];
  // The example's times are made up, so its tag stands where the start and age would.
  const start = synthetic ? "" : startText(tips, Date.now()).replace("Today ", "");

  return <section className="nba-view sheet-view" aria-label="NBA lineups" ref={rootRef}>
    {header(<>
      <b>{snapshot.slate.contestType}</b>
      {imported && <span className="nba-imported">Imported</span>}
      {start && <span>Tips {start}</span>}
      {synthetic && <><span className="nba-example">Example data</span><span>not a live slate</span></>}
      {age && <span data-level={age.level}>{age.level === "ok" ? age.text.replace("Updated", "updated") : age.text}</span>}
    </>)}
    {age?.banner && <div className="sheet-banner" role="status">{age.advice}</div>}
    {errorBox}
    <p className="sr-only" role="status">{announcement}</p>
    {tab === "players"
      ? <NbaPlayers key={resets} session={session} top={snapshot.topLineups} phone={phone}
          lineupIds={lineupIds} chart={chart}
          lineupLabel={viewing === "mine" && mine ? "In your lineup" : "In built-in lineup"}
          filters={filters} onFilters={setFilters} editor={editor} searchRef={searchRef} />
      : <NbaLineup session={session} viewing={viewing}
          onViewing={(next) => { setViewing(next); setOpen(null); setMessage(""); }}
          onReset={changeBar || solving ? null : reset}
          salaryCap={snapshot.slate.salaryCap} top={snapshot.topLineups} editor={editor}
          onCopy={copy}
          onExport={(picks: LineupPick[]) => downloadLineup(picks, viewing === "mine" ? "my-lineup.csv" : "recommended-lineup.csv")}
          message={message}
          chart={chart()}
          onChoosePlayers={() => showTab("players")}
          details={<NbaSlateDetails leftOut={leftOut} snapshot={snapshot} synthetic={synthetic} imported={imported} open={detailsOpen} onToggle={setDetailsOpen} onImport={onImport} onClear={onClear} />} />}
    {tab === "players" && <ThemeFoot />}
    {active && <Dock>
      <NewerNotice offered={newer.offered} title="Newer lineup"
        detail={session.hasChanges || mine ? "Your changes won't carry over" : undefined}
        loadedText="Loaded the newer lineup." dismissLabel="Dismiss newer lineup notice"
        onLoad={() => { leaveNotice(); newer.onLoad(); }}
        onDismiss={() => { leaveNotice(); newer.onDismiss(); }} />
      <ChangeRow session={session} onReset={reset} onOptimize={solve} />
    </Dock>}
  </section>;
}
