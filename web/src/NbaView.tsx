import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { money, updatePlayer, type LineupPick, type Player } from "./model";
import { arrangeSlots, barState, changesOf, compareText, freshness, hasEdits, inSlotOrder, withCurrent, type Changes } from "./nba";
import { NbaLineup, type Viewing } from "./NbaLineup";
import { NbaPlayers, NO_FILTERS, type Filters } from "./NbaPlayers";
import { NbaSlateDetails, openingTab, TABS, type NbaTab } from "./NbaSlateDetails";
import type { PlayerActions } from "./NbaPlayer";
import type { SlateSnapshot } from "./snapshot";
import type { PublishedSnapshot } from "./snapshot-loader";
import { Segmented } from "./AppHeader";
import { useSolver } from "./useSolver";
import { usePhone } from "./table-parts";
import "./nba.css";

const CLIPBOARD_BLOCKED = "Clipboard access was blocked. Use Export CSV to save the lineup.";

function csv(picks: LineupPick[]): string {
  return ["Slot,Player,Team,Eligibility,Salary,Projection", ...picks.map(({ slot, player }) => [slot, player.name, player.team, player.positions.join("/"), player.salary, player.projection].map((value) => `"${String(value).replaceAll('"', '""')}"`).join(","))].join("\n");
}

function download(picks: LineupPick[], filename: string) {
  const url = URL.createObjectURL(new Blob([csv(picks)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.click();
  URL.revokeObjectURL(url);
}

/** Publishes the change bar's height, so the page can leave room for it and anything can sit above it. */
function useDockHeight() {
  const observer = useRef<ResizeObserver | null>(null);
  return useCallback((node: HTMLDivElement | null) => {
    observer.current?.disconnect();
    const root = document.documentElement;
    if (!node || typeof ResizeObserver === "undefined") { root.style.removeProperty("--dock-h"); return; }
    observer.current = new ResizeObserver(() => root.style.setProperty("--dock-h", `${node.offsetHeight}px`));
    observer.current.observe(node);
  }, []);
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
  players: Player[];
  onPlayersChange: (players: Player[]) => void;
  onImport: () => void;
  onClear: () => void;
  onShowExample: () => void;
  error: string;
  onDismissError: () => void;
  /** Whether NBA is the sport on screen; its shortcuts are dead otherwise. */
  active: boolean;
};

export function NbaView({ snapshot, published, onRetry, players, onPlayersChange, onImport, onClear, onShowExample, error, onDismissError, active }: Props) {
  const phone = usePhone();
  const [tab, setTab] = useState<NbaTab>(openingTab);
  const [viewing, setViewing] = useState<Viewing>("builtin");
  const [mine, setMine] = useState<{ picks: LineupPick[]; solved: Changes } | null>(null);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [open, setOpen] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [resets, setResets] = useState(0);
  const [shown, setShown] = useState(snapshot);
  // A new snapshot drops everything that was about the last one's players, even one that reuses its version.
  if (shown !== snapshot) {
    setShown(snapshot);
    setViewing("builtin"); setMine(null); setFilters(NO_FILTERS); setOpen(null); setMessage("");
  }

  const source = useMemo(() => new Map((snapshot?.players ?? []).map((player) => [player.id, player])), [snapshot]);
  const byId = useMemo(() => new Map(players.map((player) => [player.id, player])), [players]);
  const changes = changesOf(players, source);
  const recommended = useMemo(() => inSlotOrder(snapshot?.recommendation.picks ?? []), [snapshot]);
  const builtIn = withCurrent(recommended, byId);
  const minePicks = mine && withCurrent(mine.picks, byId);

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
  const solver = useSolver(players, {
    onSolved: (picks) => {
      setMine({ picks: arrangeSlots(picks, recommended), solved: changes });
      setViewing("mine"); setTab("lineup"); setOpen(null); setMessage("");
      if (activeRef.current) document.documentElement.scrollTop = 0;
      focusNext.current = '[aria-label="Lineup shown"] button:last-child';
    },
  });
  const solving = solver.status === "solving";
  const failure = solver.status === "infeasible" || solver.status === "error" ? solver.message : "";
  const { cancel } = solver;
  useEffect(() => cancel, [snapshot, cancel]);

  const change = (next: Player[]) => {
    // A solve in flight, or a failure, was about the pool as it was.
    cancel();
    setMessage("");
    onPlayersChange(next);
  };
  const patch = (id: string, update: (player: Player) => Partial<Player>) => change(updatePlayer(players, id, update(byId.get(id)!)));
  const actions: PlayerActions = {
    project: (id, projection) => patch(id, () => ({ projection })),
    lock: (id) => patch(id, (player) => ({ locked: !player.locked, excluded: false })),
    exclude: (id) => patch(id, (player) => ({ excluded: !player.excluded, locked: false })),
    undo: (id) => {
      focusNext.current = '[data-focus="lock"]';
      patch(id, () => ({ projection: source.get(id)!.projection, locked: false, excluded: false }));
    },
  };
  const reset = () => {
    change(players.map((player) => ({ ...player, projection: source.get(player.id)!.projection, locked: false, excluded: false })));
    setMine(null); setViewing("builtin"); setResets((count) => count + 1);
    focusNext.current = '[aria-label="NBA view"] [aria-pressed="true"]';
  };
  const solve = () => { setMessage(""); solver.solve(); };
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

  const dockRef = useDockHeight();
  const errorRef = useRef<HTMLDivElement>(null);
  // Import sits at the bottom of the page, so its failure has to come into view.
  useEffect(() => { if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" }); }, [error]);

  const synthetic = snapshot?.snapshotId.startsWith("synthetic-") ?? false;
  const age = snapshot && !synthetic ? freshness(snapshot.source.updatedAt, Date.now()) : null;
  const bar = barState(changes, mine?.solved ?? null);
  const comparison = minePicks ? compareText(minePicks, builtIn, hasEdits(changes)) : "";
  const announcement = solving ? "Optimizing your lineup…" : bar ? bar.text : mine && viewing === "mine" ? `Your lineup is ready. ${comparison}` : "";

  const copy = async (picks: LineupPick[]) => {
    const text = picks.map(({ slot, player }) => `${slot}\t${player.name}\t${player.team}\t${player.positions.join("/")}\t${money(player.salary)}\t${player.projection.toFixed(1)}`).join("\n");
    try {
      await navigator.clipboard.writeText(`Slot\tPlayer\tTeam\tEligible\tSalary\tProjection\n${text}`);
      setMessage(viewing === "mine" ? "Copied your lineup (Mine)." : "Copied the built-in lineup.");
    } catch {
      setMessage(CLIPBOARD_BLOCKED);
    }
  };

  const errorBox = error && <div className="nba-error" ref={errorRef}><span role="alert">{error}</span><button type="button" className="nba-link" onClick={onDismissError}>Dismiss</button></div>;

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
    {age && age.level !== "ok" && <div className="sheet-banner" role="status">{age.advice}</div>}
    {errorBox}
    <p className="sr-only" role="status">{announcement}</p>
    {tab === "players"
      ? <NbaPlayers players={players} source={source} top={snapshot.topLineups} phone={phone}
          lineupIds={new Set((viewing === "mine" && minePicks ? minePicks : builtIn).map(({ player }) => player.id))}
          lineupLabel={viewing === "mine" && minePicks ? "In your lineup" : "In built-in lineup"}
          filters={filters} onFilters={setFilters} open={open} onOpen={setOpen} actions={actions} searchRef={searchRef} resets={resets} />
      : <NbaLineup builtIn={builtIn} mine={minePicks} viewing={viewing} phone={phone}
          onViewing={(next) => { setViewing(next); setOpen(null); setMessage(""); }}
          comparison={comparison} onReset={bar || solving ? null : reset}
          source={source} players={players} salaryCap={snapshot.slate.salaryCap} top={snapshot.topLineups}
          open={open} onOpen={setOpen} actions={actions}
          onCopy={(picks) => void copy(picks)}
          onExport={(picks) => download(picks, viewing === "mine" ? "my-lineup.csv" : "recommended-lineup.csv")}
          status={<p className="nba-status" role="status">{message}</p>}
          solving={solving} hasChanges={changes.size > 0} onChoosePlayers={() => showTab("players")}
          details={<NbaSlateDetails snapshot={snapshot} synthetic={synthetic} open={detailsOpen} onToggle={setDetailsOpen} onImport={onImport} onClear={onClear} />} />}
    {(bar || solving || failure) && <div className="nba-dock" ref={dockRef}>
      <div className="nba-bar" role="group" aria-label="Changes">
        <span className="nba-count">{solving ? "Optimizing…" : bar?.text ?? "Not optimized"}</span>
        {(bar || mine) && <button type="button" className="nba-link" onClick={reset}>Reset</button>}
        {solving
          ? <button type="button" className="nba-primary" onClick={cancel}>Cancel</button>
          : (bar?.canOptimize ?? true) && <button type="button" className="nba-primary" onClick={solve} aria-keyshortcuts="Meta+Enter Control+Enter">Optimize</button>}
      </div>
      {failure && <p className="nba-fail" role="alert">{failure}</p>}
    </div>}
  </section>;
}
