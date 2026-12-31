import { useEffect, useRef, useState } from "react";
import { SLOTS, type LineupPick } from "./model";
import { nbaFreshness, oldDataWarning, projectionsText } from "./etr-freshness";
import type { EtrCheck } from "./etr-status";
import { FreshnessLine } from "./Freshness";
import { startText } from "./nba";
import { NbaLineup } from "./NbaLineup";
import { NbaPlayers, NO_FILTERS, POSITIONS, type Filters } from "./NbaPlayers";
import { NbaSlateDetails } from "./NbaSlateDetails";
import { openingTab, TABS, type Tab } from "./OpenOn";
import { markedIds, type Viewing } from "./LineupLayout";
import { LineupLoading, SkeletonLine, useSlow } from "./LineupSkeleton";
import { Notice, Say } from "./Say";
import { copyLineup, downloadLineup, NO_COPY } from "./lineup-export";
import { useLineupShortcuts } from "./useLineupShortcuts";
import { usePriceChart } from "./usePriceChart";
import type { SlateSnapshot } from "./snapshot";
import { failureText } from "./load-failure";
import type { PublishedSnapshot } from "./snapshot-loader";
import { InHeader, Segmented, ThemeFoot } from "./AppHeader";
import { useLineupSession, type PlayerActions } from "./useLineupSession";
import { useWide } from "./table-parts";
import { Sides } from "./Sides";
import { useOpenRow } from "./useOpenRow";
import { useSolveView } from "./useSolveView";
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
  /** The pipeline's checks of the snapshot on screen; absent when it reports none. */
  check?: EtrCheck;
  /** ETR's time for the data on screen, when it is later than the snapshot's own. */
  updatedAt?: string;
  /** A newer published snapshot than the one on screen: `held` is its time, also once the notice is dismissed. */
  newer: { offered: boolean; held?: string; heldAt?: number; loads: number; onLoad: () => void; onDismiss: () => void };
};

export function NbaView({ snapshot, published, onRetry, onImport, onClear, onShowExample, error, onDismissError, active, imported, check, updatedAt, newer }: Props) {
  const wide = useWide();
  const [tab, setTab] = useState<Tab>(() => openingTab("NBA"));
  const [viewing, setViewing] = useState<Viewing>("builtin");
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const { setOpen, editorOf } = useOpenRow(wide, setTab);
  const [copied, setCopied] = useState(NO_COPY);
  const [detailsOpen, setDetailsOpen] = useState(false);
  /** Whether the heading line has asked for Slate details, which then take focus. */
  const [asked, setAsked] = useState(false);
  /** Keys the players table, so a reset rebuilds its row order. */
  const [resets, setResets] = useState(0);
  const [shown, setShown] = useState(snapshot);
  // A new snapshot drops everything that was about the last one's players, even one that reuses its version.
  if (shown !== snapshot) {
    setShown(snapshot);
    setViewing("builtin"); setFilters(NO_FILTERS); setOpen(null); setCopied(NO_COPY);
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
      setViewing("mine"); setTab("lineup"); setOpen(null); setCopied(NO_COPY);
      if (activeRef.current) document.documentElement.scrollTop = 0;
      focusNext.current = '[aria-label="Lineup shown"] button:last-child';
    },
  });
  /** Where focus goes when the control in use is about to disappear. A wide screen has no page tabs. */
  const home = wide ? '[aria-label="Lineup shown"] [aria-pressed="true"]' : '[aria-label="NBA view"] [aria-pressed="true"]';
  const { builtIn, mine, comparison, changeBar, solving, cancel } = session;
  const solveView = useSolveView(session, tab, (place) => { setViewing(place.viewing); setTab(place.tab); });

  // A message was about the pool as it was.
  const actions: PlayerActions = {
    ...session.actions,
    project: (id, projection) => { setCopied(NO_COPY); session.actions.project(id, projection); },
    lock: (id) => { setCopied(NO_COPY); session.actions.lock(id); },
    exclude: (id) => { setCopied(NO_COPY); session.actions.exclude(id); },
    undo: (id) => {
      focusNext.current = '[data-focus="lock"]';
      setCopied(NO_COPY);
      session.actions.undo(id);
    },
  };
  const reset = () => {
    solveView.reset();
    session.reset();
    setCopied(NO_COPY); setResets((count) => count + 1);
    focusNext.current = home;
  };
  const solve = () => {
    setCopied(NO_COPY); setOpen(null);
    solveView.start({ tab, viewing });
    document.documentElement.scrollTop = 0;
    session.optimize();
  };
  const showTab = (next: Tab) => {
    setTab(next); setOpen(null); setCopied(NO_COPY);
  };

  const showDetails = () => {
    showTab("lineup"); setDetailsOpen(true); setAsked(true);
  };

  useLineupShortcuts({
    enabled: active && snapshot !== null,
    onSearch: () => {
      if (wide || tab === "players") searchRef.current?.focus();
      else { focusNext.current = "search"; showTab("players"); }
    },
    onSolve: () => { if (solving) cancel(); else solve(); },
  });

  const lineupIds = markedIds(viewing, mine, builtIn, wide || tab === "lineup");
  const { chart, leftOut, above } = usePriceChart({
    players: session.players, source: session.source, lineup: lineupIds, byPosition: false, solving,
    rootRef, wide, tab, onTab: (next) => { setTab(next); setCopied(NO_COPY); }, onOpen: setOpen,
    onClearFilters: () => setFilters({ ...NO_FILTERS, sort: filters.sort }),
  });

  /** The first request is out, and has been for long enough to show what is coming. */
  const slow = useSlow(!snapshot && !published);
  const errorRef = useRef<HTMLDivElement>(null);
  // Import sits at the bottom of the page, so its failure has to come into view.
  useEffect(() => { if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" }); }, [error]);

  const synthetic = snapshot?.snapshotId.startsWith("synthetic-") ?? false;
  /** The notice's buttons, and the timeline's Load, disappear with the offer. */
  const leaveNotice = () => { focusNext.current = home; };
  const loadNewer = () => { leaveNotice(); newer.onLoad(); };

  const fresh = snapshot && !synthetic ? {
    ...nbaFreshness({ ...snapshot.source, updatedAt: updatedAt ?? snapshot.source.updatedAt }, check),
    held: newer.held ? { time: newer.held, name: "lineup", load: loadNewer } : undefined,
    dataHeldAt: newer.heldAt,
  } : undefined;
  const warning = fresh && oldDataWarning(fresh.time, Date.now());
  const announcement = solving ? "Optimizing your lineup…" : changeBar ? changeBar.text : mine && viewing === "mine" ? `Your lineup is ready. ${comparison}` : "";

  const copy = async (picks: LineupPick[]) => {
    const said = await copyLineup(picks, viewing === "mine");
    setCopied(said);
    return said.ok;
  };

  const errorBox = error && <div ref={errorRef}><Notice tone="bad" role="alert" onDismiss={onDismissError}>{error}</Notice></div>;

  /** The sport's tabs and its line under the heading, which names the slate, its start and the data's age. */
  const header = (line: React.ReactNode, tabs = true) => <>
    {tabs && !wide && <InHeader slot="tabs" active={active}><Segmented label="NBA view" options={TABS} value={tab} onChange={showTab} /></InHeader>}
    <InHeader slot="line" active={active}><div className="sheet-fresh">{line}</div></InHeader>
  </>;

  if (!snapshot && !published) return <section className="nba-view sheet-view" aria-label="NBA lineups">
    {header(slow && <SkeletonLine width={210} />)}
    <p className="sr-only" role="status">{slow ? "Loading the latest lineup…" : ""}</p>
    {slow && <LineupLoading slots={SLOTS} positions={POSITIONS} tab={tab} wide={wide} />}
    <ThemeFoot />
  </section>;

  if (!snapshot) {
    const importButton = (main?: boolean) => <button type="button" className={main ? "say-main" : undefined} onClick={onImport}>Import snapshot</button>;
    const example = <button type="button" className="say-text" onClick={onShowExample}>Show example data</button>;
    return <section className="nba-view sheet-view" aria-label="NBA lineups">
      {header(<b>Classic</b>, false)}
      {errorBox}
      <div className="lineup-page">
        {published?.status === "failed"
          ? <Say role="alert" title="Couldn't load the lineup" body={failureText(published.reason)}>
            <button type="button" className="say-main" onClick={onRetry}>Try again</button>{importButton()}{example}
          </Say>
          : published?.status === "unpublished"
            ? <Say title="No lineup yet" body="Nothing has been published for today. You can import a saved one.">{importButton(true)}{example}</Say>
            : <Say title="No snapshot loaded" body="Import a saved recommendation with its matching player pool to see the real pipeline output here.">{importButton(true)}{example}</Say>}
      </div>
      <ThemeFoot />
    </section>;
  }

  const tips = snapshot.players.flatMap(({ tipoff }) => tipoff ? [tipoff] : []).sort((x, y) => Date.parse(x) - Date.parse(y))[0];
  // The example's times are made up, so its tag stands where the start and age would.
  const start = synthetic ? "" : startText(tips, Date.now(), { today: false });

  const players = () => <NbaPlayers key={resets} session={session} top={snapshot.topLineups} wide={wide}
    lineupIds={lineupIds} chart={chart} above={above}
    lineupLabel={viewing === "mine" && mine ? "In your lineup" : "In built-in lineup"}
    filters={filters} onFilters={setFilters} editor={editorOf("players", actions)} searchRef={searchRef} />;
  const lineup = () => <NbaLineup session={session} viewing={viewing}
    onViewing={(next) => { solveView.forget(); setViewing(next); setOpen(null); setCopied(NO_COPY); }}
    onReset={changeBar || solving ? null : reset}
    salaryCap={snapshot.slate.salaryCap} top={snapshot.topLineups} editor={editorOf("lineup", actions)}
    onCopy={copy}
    onExport={(picks: LineupPick[]) => downloadLineup(picks, viewing === "mine" ? "my-lineup.csv" : "recommended-lineup.csv")}
    onShared={setCopied} projections={fresh && projectionsText(fresh)}
    copied={copied}
    chart={wide ? null : chart()}
    onChoosePlayers={wide ? null : () => showTab("players")}
    details={<NbaSlateDetails leftOut={leftOut} fresh={fresh} asked={asked} onAsked={() => setAsked(false)} snapshot={snapshot} synthetic={synthetic} imported={imported} open={detailsOpen} onToggle={setDetailsOpen} onImport={onImport} onClear={onClear} />} />;

  return <section className="nba-view sheet-view" aria-label="NBA lineups" ref={rootRef}>
    {header(<>
      <b>{snapshot.slate.contestType}</b>
      {imported && <span className="nba-imported">Imported</span>}
      {start && <span>Tips {start}</span>}
      {synthetic && <><span className="data-tag">Example data</span><span>not a live slate</span></>}
      {fresh && <FreshnessLine source={fresh} onOpen={showDetails} />}
    </>)}
    {warning && <Notice tone={warning.tone}>{warning.advice}</Notice>}
    {errorBox}
    <p className="sr-only" role="status">{announcement}</p>
    {wide ? <Sides left={lineup()} right={players()} /> : tab === "players" ? players() : lineup()}
    {!wide && tab === "players" && <ThemeFoot />}
    {active && <Dock>
      <NewerNotice offered={newer.offered} title="Newer lineup"
        detail={session.hasChanges || mine ? "Your changes won't carry over" : undefined}
        loads={newer.loads} loadedText="Loaded the newer lineup." dismissLabel="Dismiss newer lineup notice"
        onLoad={loadNewer}
        onDismiss={() => { leaveNotice(); newer.onDismiss(); }} />
      <ChangeRow session={session} onReset={reset} onOptimize={solve} />
    </Dock>}
  </section>;
}
