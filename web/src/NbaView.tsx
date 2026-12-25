import { useEffect, useRef, useState } from "react";
import type { LineupPick } from "./model";
import { clipboardText, csvText, freshness } from "./nba";
import { NbaLineup, type Viewing } from "./NbaLineup";
import { NbaPlayers, NO_FILTERS, type Filters } from "./NbaPlayers";
import { NbaSlateDetails, openingTab, TABS, type NbaTab } from "./NbaSlateDetails";
import type { RowEditor } from "./NbaPlayer";
import type { SlateSnapshot } from "./snapshot";
import type { PublishedSnapshot } from "./snapshot-loader";
import { Segmented } from "./AppHeader";
import { useLineupSession, type PlayerActions } from "./useLineupSession";
import { usePhone } from "./table-parts";
import { Dock, NewerNotice } from "./Dock";
import "./nba.css";

const CLIPBOARD_BLOCKED = "Clipboard access was blocked. Use Export CSV to save the lineup.";

function download(picks: LineupPick[], filename: string) {
  const url = URL.createObjectURL(new Blob([csvText(picks)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.click();
  URL.revokeObjectURL(url);
}

/** Held back briefly, so a quick load doesn't flash it. */
function Loading() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 300);
    return () => clearTimeout(timer);
  }, []);
  return <p className="nba-loading" role="status">{slow ? "Loading the latest lineup…" : ""}</p>;
}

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
  /** A newer published snapshot than the one on screen. */
  newer: { offered: boolean; onLoad: () => void; onDismiss: () => void };
};

export function NbaView({ snapshot, published, onRetry, onImport, onClear, onShowExample, error, onDismissError, active, newer }: Props) {
  const phone = usePhone();
  const [tab, setTab] = useState<NbaTab>(openingTab);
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
    else rootRef.current?.querySelector<HTMLElement>(target)?.focus({ preventScroll: true });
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
  const { builtIn, mine, comparison, changeBar, solving, failure, cancel } = session;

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
  const showTab = (next: NbaTab) => {
    setTab(next); setOpen(null); setMessage("");
  };

  useEffect(() => {
    if (!active || !snapshot) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes((event.target as HTMLElement).tagName);
      if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey && !typing) {
        event.preventDefault();
        if (tab === "players") searchRef.current?.focus();
        else { focusNext.current = "search"; showTab("players"); }
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        if (solving) cancel();
        else solve();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const errorRef = useRef<HTMLDivElement>(null);
  // Import sits at the bottom of the page, so its failure has to come into view.
  useEffect(() => { if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" }); }, [error]);

  const synthetic = snapshot?.snapshotId.startsWith("synthetic-") ?? false;
  const age = snapshot && !synthetic ? freshness(snapshot.source.updatedAt, Date.now()) : null;
  const announcement = solving ? "Optimizing your lineup…" : changeBar ? changeBar.text : mine && viewing === "mine" ? `Your lineup is ready. ${comparison}` : "";

  const copy = async (picks: LineupPick[]) => {
    try {
      await navigator.clipboard.writeText(clipboardText(picks));
      setMessage(viewing === "mine" ? "Copied your lineup (Mine)." : "Copied the built-in lineup.");
    } catch {
      setMessage(CLIPBOARD_BLOCKED);
    }
  };

  const errorBox = error && <div className="nba-error" ref={errorRef}><span role="alert">{error}</span><button type="button" className="nba-link" onClick={onDismissError}>Dismiss</button></div>;

  /** The notice's buttons disappear with it. */
  const leaveNotice = () => { focusNext.current = '[aria-label="NBA view"] [aria-pressed="true"]'; };

  const tabs = <Segmented label="NBA view" options={TABS} value={tab} onChange={showTab} />;

  // The blank lines stand in for the slate name and its age, so the title and switch don't move once it loads.
  if (!snapshot && !published) return <section className="nba-view sheet-view" aria-label="NBA lineups">
    <div className="sheet-heading nba-heading">
      <div><h1>NBA projections</h1><p className="sheet-fresh" aria-hidden="true"><span>&nbsp;</span><span>&nbsp;</span></p></div>
      {tabs}
    </div>
    <Loading />
  </section>;

  if (!snapshot) return <section className="nba-view sheet-view" aria-label="NBA lineups">
    <div className="sheet-heading"><h1>NBA projections</h1></div>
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
  </section>;

  return <section className="nba-view sheet-view" aria-label="NBA lineups" ref={rootRef}>
    <div className="sheet-heading nba-heading">
      <div>
        <h1>NBA projections</h1>
        {/* Two lines on a phone, as on NFL, so the title and switch sit where they do there. */}
        <p className="sheet-fresh">
          {synthetic && <span className="nba-example-line"><span className="nba-example">Example data</span></span>}
          <span>{snapshot.slate.name}</span>
          {age && <span data-level={age.level}>{age.text}</span>}
        </p>
      </div>
      {tabs}
    </div>
    {age?.banner && <div className="sheet-banner" role="status">{age.advice}</div>}
    {errorBox}
    <p className="sr-only" role="status">{announcement}</p>
    {tab === "players"
      ? <NbaPlayers key={resets} session={session} top={snapshot.topLineups} phone={phone}
          lineupIds={new Set((viewing === "mine" && mine ? mine : builtIn).map(({ player }) => player.id))}
          lineupLabel={viewing === "mine" && mine ? "In your lineup" : "In built-in lineup"}
          filters={filters} onFilters={setFilters} editor={editor} searchRef={searchRef} />
      : <NbaLineup session={session} viewing={viewing} phone={phone}
          onViewing={(next) => { setViewing(next); setOpen(null); setMessage(""); }}
          onReset={changeBar || solving ? null : reset}
          salaryCap={snapshot.slate.salaryCap} top={snapshot.topLineups} editor={editor}
          onCopy={(picks) => void copy(picks)}
          onExport={(picks) => download(picks, viewing === "mine" ? "my-lineup.csv" : "recommended-lineup.csv")}
          status={<p className="nba-status" role="status">{message}</p>}
          onChoosePlayers={() => showTab("players")}
          details={<NbaSlateDetails snapshot={snapshot} synthetic={synthetic} open={detailsOpen} onToggle={setDetailsOpen} onImport={onImport} onClear={onClear} />} />}
    {active && <Dock>
      <NewerNotice offered={newer.offered} title="Newer lineup available"
        detail={session.hasChanges || mine ? "Your changes won't carry over" : undefined}
        loadedText="Loaded the newer lineup." dismissLabel="Dismiss newer lineup notice"
        onLoad={() => { leaveNotice(); newer.onLoad(); }}
        onDismiss={() => { leaveNotice(); newer.onDismiss(); }} />
      {(changeBar || solving || failure) && <div className="dock-bar">
        <div className="dock-row" role="group" aria-label="Changes">
          <span className="nba-count">{solving ? "Optimizing…" : changeBar?.text ?? "Not optimized"}</span>
          {(changeBar || mine) && <button type="button" className="nba-link" onClick={reset}>Reset</button>}
          {solving
            ? <button type="button" className="nba-primary" onClick={cancel}>Cancel</button>
            : (changeBar?.canOptimize ?? true) && <button type="button" className="nba-primary" onClick={solve} aria-keyshortcuts="Meta+Enter Control+Enter">Optimize</button>}
        </div>
        {failure && <p className="nba-fail" role="alert">{failure}</p>}
      </div>}
    </Dock>}
  </section>;
}
