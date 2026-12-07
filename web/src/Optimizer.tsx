import React, { useMemo, useState } from "react";
import {
  columnFilteringFeature,
  createFilteredRowModel,
  createSortedRowModel,
  flexRender,
  globalFilteringFeature,
  rowSortingFeature,
  sortFn_basic,
  sortFn_text,
  tableFeatures,
  useTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import {
  Activity, ArrowDownUp, ArrowLeftRight, BadgeCheck, Ban, BarChart3, Check, ChevronDown, CircleHelp,
  Clock3, Filter, LockKeyhole, RotateCcw, Search, Sparkles, Target, WandSparkles, X,
} from "lucide-react";
import type { LineupPick, Player } from "./model";
import { money, SLOTS } from "./model";
import { Button } from "./components/ui/button";
import "./style.css";

const tableFeaturesConfig = tableFeatures({
  columnFilteringFeature,
  globalFilteringFeature,
  rowSortingFeature,
  filteredRowModel: createFilteredRowModel(),
  sortedRowModel: createSortedRowModel(),
  sortFns: { basic: sortFn_basic, text: sortFn_text },
});

export function Optimizer({ initialPlayers, onBack, onPlayersChange, onPoolChanged, onSolved, theme, onThemeChange }: { initialPlayers: Player[]; onBack: () => void; onPlayersChange: (players: Player[]) => void; onPoolChanged: () => void; onSolved: (picks: LineupPick[]) => void; theme: "light" | "dark"; onThemeChange: () => void }) {

type SolveMessage = { requestId: string; kind: "success"; result: { picks: LineupPick[]; objective: number; salary: number } }
  | { requestId: string; kind: "infeasible" | "error"; detail: string };
type SolveState = { status: "idle" | "solving" | "error" | "infeasible"; message?: string };

  const [players, setPlayers] = useState(initialPlayers);
  const [original] = useState(initialPlayers);
  const [lineup, setLineup] = useState<LineupPick[]>([]);
  const [solvedFingerprint, setSolvedFingerprint] = useState("");
  const [solveState, setSolveState] = useState<SolveState>({ status: "idle" });
  const [query, setQuery] = useState("");
  const [positionFilter, setPositionFilter] = useState("All positions");
  const [teamFilter, setTeamFilter] = useState("All teams");
  const [sorting, setSorting] = useState<SortingState>([{ id: "projection", desc: true }]);
  const searchRef = React.useRef<HTMLInputElement>(null);
  const lastSentPlayersRef = React.useRef(initialPlayers);
  const workerRef = React.useRef<Worker | null>(null);
  const requestRef = React.useRef(0);
  const selected = useMemo(() => new Set(lineup.map(({ player }) => player.id)), [lineup]);
  const activePlayers = players.filter((player) => !player.excluded);
  const currentSalary = lineup.reduce((sum, pick) => sum + pick.player.salary, 0);
  const currentPoints = lineup.reduce((sum, pick) => sum + pick.player.projection, 0);
  const currentFingerprint = players.map(({ id, projection, locked, excluded }) => `${id}:${projection}:${locked ? 1 : 0}:${excluded ? 1 : 0}`).join("|");
  const poolHasEdits = Boolean(lineup.length && solvedFingerprint !== currentFingerprint);

  const invalidateSolve = () => {
    requestRef.current += 1;
    workerRef.current?.terminate();
    workerRef.current = null;
    setSolveState({ status: "idle" });
  };
  const updatePlayer = (id: string, update: Partial<Player>) => {
    invalidateSolve();
    onPoolChanged();
    setPlayers((current) => current.map((player) => player.id === id ? { ...player, ...update } : player));
  };
  const solve = () => {
    workerRef.current?.terminate();
    const requestId = String(++requestRef.current);
    const worker = new Worker(new URL("./solver.worker.ts", import.meta.url), { type: "module" });
    workerRef.current = worker;
    setSolveState({ status: "solving" });
    worker.onmessage = (event: MessageEvent<SolveMessage>) => {
      const message = event.data;
      if (message.requestId !== requestId || requestId !== String(requestRef.current)) return;
      worker.terminate();
      workerRef.current = null;
      if (message.kind === "success") {
        setLineup(message.result.picks);
        onSolved(message.result.picks);
        setSolvedFingerprint(currentFingerprint);
        setSolveState({ status: "idle" });
      } else {
        setSolveState({ status: message.kind, message: message.detail });
      }
    };
    worker.onerror = (event) => {
      if (requestId !== String(requestRef.current)) return;
      worker.terminate();
      workerRef.current = null;
      setSolveState({ status: "error", message: event.message || "The solver worker stopped unexpectedly." });
    };
    worker.postMessage({ players, requestId });
  };
  const cancelSolve = () => {
    invalidateSolve();
  };
  const resetEdits = () => {
    cancelSolve();
    onPoolChanged();
    setPlayers(original.map((player) => ({ ...player, locked: false, excluded: false })));
    setLineup([]);
    onSolved([]);
  };
  const resetProjections = () => {
    invalidateSolve();
    onPoolChanged();
    setPlayers((current) => current.map((player) => ({ ...player, projection: original.find((item) => item.id === player.id)!.projection })));
  };
  React.useEffect(() => () => workerRef.current?.terminate(), []);
  React.useEffect(() => {
    if (players !== lastSentPlayersRef.current) {
      onPlayersChange(players);
      lastSentPlayersRef.current = players;
    }
  }, [players, onPlayersChange]);
  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey && !["INPUT", "TEXTAREA"].includes((event.target as HTMLElement).tagName)) {
        event.preventDefault();
        searchRef.current?.focus();
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        if (workerRef.current) cancelSolve();
        else solve();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const columns = useMemo<ColumnDef<typeof tableFeaturesConfig, Player>[]>(() => [
    {
      accessorKey: "name", header: "Player", sortFn: "text",
      cell: ({ row }) => {
        const player = row.original;
        const initials = player.name.split(" ").slice(-2).map((part) => part[0]).join("");
        return <div className="player-cell"><div className={`avatar avatar-${player.team.slice(0, 2).toLowerCase()}`}>{initials}</div><div><div className="player-name">{player.name}</div><div className="player-meta">{player.team} <span>·</span> {player.positions.join(" / ")}</div></div></div>;
      },
    },
    { accessorKey: "salary", sortFn: "basic", header: "Salary", cell: ({ getValue }) => <span className="tabular">{money(getValue<number>())}</span> },
    {
      accessorKey: "projection", sortFn: "basic", header: "FPTS",
      cell: ({ row, getValue }) => <label className="projection-edit"><input aria-label={`Projection for ${row.original.name}`} type="number" min="0" step="0.1" value={getValue<number>()} onChange={(event) => updatePlayer(row.original.id, { projection: Number(event.target.value) })} /><span>pts</span></label>,
    },
    { accessorKey: "minutes", sortFn: "basic", header: "MIN", cell: ({ getValue }) => <span className="muted tabular">{getValue<number>()}</span> },
    {
      id: "actions", header: "",
      cell: ({ row }) => {
        const player = row.original;
        return <div className="row-actions">
          <button className={`icon-btn compact ${player.locked ? "is-locked" : ""}`} aria-label={`${player.locked ? "Unlock" : "Lock"} ${player.name}`} aria-pressed={player.locked} onClick={() => updatePlayer(player.id, { locked: !player.locked, excluded: false })}><LockKeyhole size={15} /></button>
          <button className={`icon-btn compact ${player.excluded ? "is-excluded" : ""}`} aria-label={`${player.excluded ? "Include" : "Exclude"} ${player.name}`} aria-pressed={player.excluded} onClick={() => updatePlayer(player.id, { excluded: !player.excluded, locked: false })}>{player.excluded ? <Check size={15} /> : <Ban size={15} />}</button>
        </div>;
      },
    },
  ], []);

  const table = useTable({
    features: tableFeaturesConfig,
    data: players,
    columns,
    state: { sorting, globalFilter: query },
    onSortingChange: setSorting,
    onGlobalFilterChange: setQuery,
    globalFilterFn: (row, _columnId, filter) => `${row.original.name} ${row.original.team} ${row.original.positions.join(" ")}`.toLowerCase().includes(String(filter).toLowerCase()),
  });
  const visibleRows = table.getRowModel().rows.filter(({ original: player }) => (positionFilter === "All positions" || player.positions.includes(positionFilter)) && (teamFilter === "All teams" || player.team === teamFilter));
  const teams = [...new Set(players.map((player) => player.team))].sort();

  return <main className="app-shell">
    <header className="topbar"><a className="brand" href="#top" aria-label="Slate dashboard"><div className="brand-mark"><Activity size={18} strokeWidth={2.4} /></div><span>slate<span className="brand-dot">.</span></span></a><div className="topbar-right"><button className="theme-toggle" type="button" onClick={onThemeChange} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} aria-pressed={theme === "dark"}>{theme === "dark" ? "☼" : "☾"}<span>{theme === "dark" ? "Light" : "Dark"}</span></button></div></header>
    <div className="page-wrap" id="top">
      <section className="slate-header"><div><button className="back-link" onClick={onBack}>← Slate overview</button><h1>Customize lineup</h1><p>Explore the saved player pool and run a personal what-if solve.</p></div><div className="hero-actions"><button className="ghost-btn" onClick={resetEdits}><RotateCcw size={15} /> Reset edits</button><button className="secondary-btn" disabled={!players.some((player) => player.projection !== original.find((item) => item.id === player.id)?.projection)} onClick={resetProjections}><ArrowLeftRight size={15} /> Reset projections</button></div></section>
      <section className="slate-strip" aria-label="Slate details"><div className="strip-item"><span className="strip-icon"><BarChart3 size={16} /></span><div><span className="strip-label">PLAYER POOL</span><strong>{activePlayers.length} <small>players</small></strong></div></div><div className="strip-separator" /><div className="strip-item"><span className="strip-icon"><Clock3 size={16} /></span><div><span className="strip-label">SLATE TYPE</span><strong>Classic <small>DraftKings</small></strong></div></div><div className="strip-separator" /><div className="strip-item"><span className="strip-icon"><Target size={16} /></span><div><span className="strip-label">ROSTER</span><strong>8 <small>slots · $50k cap</small></strong></div></div></section>

      <section className="workspace-grid">
        <div className="pool-panel panel">
          <div className="panel-heading"><div><div className="section-overline">01 <span>/</span> PLAYER POOL</div><h2>Slate players <span className="count-pill">{visibleRows.length}</span></h2></div></div>
          <div className="pool-toolbar"><label className="searchbox"><Search size={16} /><input ref={searchRef} aria-label="Search players" placeholder="Find a player or team…" value={query} onChange={(event) => setQuery(event.target.value)} /><kbd>/</kbd></label><div className="filter-wrap"><Filter size={14} /><select aria-label="Filter by position" value={positionFilter} onChange={(event) => setPositionFilter(event.target.value)}><option>All positions</option>{["PG", "SG", "SF", "PF", "C"].map((position) => <option key={position}>{position}</option>)}</select><ChevronDown size={13} /></div><div className="filter-wrap team-filter"><select aria-label="Filter by team" value={teamFilter} onChange={(event) => setTeamFilter(event.target.value)}><option>All teams</option>{teams.map((team) => <option key={team}>{team}</option>)}</select><ChevronDown size={13} /></div></div>
          <div className="table-scroll"><table className="player-table"><thead><tr>{table.getHeaderGroups()[0].headers.map((header) => <th key={header.id} className={header.id === "actions" ? "actions-head" : ""}><button className="th-button" onClick={header.column.getToggleSortingHandler()}>{flexRender(header.column.columnDef.header, header.getContext())}{header.column.getCanSort() && <ArrowDownUp size={11} className={header.column.getIsSorted() ? "sort-active" : "sort-icon"} />}{header.column.getIsSorted() === "desc" ? <span className="sr-only">sorted descending</span> : null}</button></th>)}</tr></thead><tbody>{visibleRows.map((row) => <tr key={row.id} className={`${selected.has(row.original.id) ? "in-lineup" : ""} ${row.original.locked ? "locked-row" : ""} ${row.original.excluded ? "excluded-row" : ""}`}><td>{flexRender(table.getColumn("name")!.columnDef.cell, row.getAllCells()[0].getContext())}</td><td>{flexRender(table.getColumn("salary")!.columnDef.cell, row.getAllCells()[1].getContext())}</td><td>{flexRender(table.getColumn("projection")!.columnDef.cell, row.getAllCells()[2].getContext())}</td><td>{flexRender(table.getColumn("minutes")!.columnDef.cell, row.getAllCells()[3].getContext())}</td><td>{flexRender(table.getColumn("actions")!.columnDef.cell, row.getAllCells()[4].getContext())}</td></tr>)}</tbody></table>{visibleRows.length === 0 && <div className="empty-state"><Search size={20} /><strong>No players match</strong><span>Try a different name, team, or position.</span></div>}</div>
          <div className="pool-footer"><span>Showing <strong>{visibleRows.length}</strong> of {activePlayers.length} players</span><span className="pool-legend"><LockKeyhole size={12} /> locked <span className="legend-dot" /> excluded from pool</span></div>
        </div>

        <aside className="lineup-panel panel" aria-label="Lineup builder">
          <div className="panel-heading lineup-heading"><div><div className="section-overline">02 <span>/</span> PERSONAL BUILD</div><h2>Browser solve</h2></div></div>
          <div className="projection-card"><div className="projection-card-top"><span>PROJECTED POINTS</span><span className="projection-trend"><Activity size={13} /> CURRENT POOL</span></div><div className="projection-number">{lineup.length ? currentPoints.toFixed(1) : "—"}<span>pts</span></div><div className="projection-meter"><span style={{ width: `${Math.min(currentPoints / 300 * 100, 100)}%` }} /></div><div className="projection-scale"><span>0</span><span>{lineup.length ? `${lineup.length}/8 slots filled` : "Run a personal solve"}</span><span>300</span></div></div>
          <div className="salary-block"><div className="salary-label-row"><span>SALARY USED</span><strong className={currentSalary > 50000 ? "over-cap" : ""}>{money(currentSalary)} <small>/ {money(50000)}</small></strong></div><div className="salary-track"><span className={currentSalary > 50000 ? "over" : ""} style={{ width: `${Math.min(currentSalary / 50000 * 100, 100)}%` }} /></div><div className="salary-foot"><span>{currentSalary ? `${money(50000 - currentSalary)} remaining` : "Choose players to begin"}</span><span>{lineup.length}/8 players</span></div></div>
          <div className="roster-title"><span>ROSTER</span><span>PLAYER <i>·</i> SALARY</span></div><div className="roster-slots">{SLOTS.map((slot) => {
            const pick = lineup.find((item) => item.slot === slot);
            return <div className={`roster-slot ${pick ? "filled" : ""}`} key={slot}><div className={`slot-code slot-${slot.toLowerCase()}`}>{slot}</div>{pick ? <><div className="slot-player"><strong>{pick.player.name}</strong><span>{pick.player.team} · {pick.player.positions.join(" / ")}</span></div><div className="slot-stats"><strong>{money(pick.player.salary)}</strong><span>{pick.player.projection.toFixed(1)} pts</span></div></> : <div className="empty-slot"><span>Open roster slot</span><span>—</span></div>}</div>;
          })}</div>
          <div className="lineup-status" aria-live="polite">{solveState.status === "solving" ? <><span className="spinner" /> HiGHS is building your lineup…</> : solveState.status === "infeasible" ? <><Ban size={15} /> <span>{solveState.message}</span></> : solveState.status === "error" ? <><CircleHelp size={15} /> <span>{solveState.message}</span></> : poolHasEdits && lineup.length ? <><span className="status-dot amber" /> Changes ready — optimize again to refresh.</> : lineup.length ? <><BadgeCheck size={15} /> Optimal build from this slate.</> : <><Sparkles size={15} /> Set your player pool, then run the optimizer.</>}</div>
          <Button variant="default" className={`solve-btn ${solveState.status === "solving" ? "is-busy" : ""}`} onClick={solveState.status === "solving" ? cancelSolve : solve} aria-label={solveState.status === "solving" ? "Cancel optimization" : "Optimize lineup"} aria-keyshortcuts="Meta+Enter Control+Enter">{solveState.status === "solving" ? <><X size={17} /> Cancel solve</> : <><WandSparkles size={17} /> Optimize lineup <span>⌘ ↵</span></>}</Button>
          <div className="solver-foot"><span><span className="engine-dot" /> HiGHS · WebAssembly</span><span>Runs privately in your browser</span></div>
        </aside>
      </section>
      <footer className="page-footer"><span>PERSONAL OPTIMIZER <span className="footer-dot">/</span> PRIVATE IN THIS BROWSER</span><span>Personal edits never replace the snapshot recommendation.</span></footer>
    </div>
  </main>;
}


