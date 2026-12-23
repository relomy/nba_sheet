import React, { useCallback, useMemo, useState } from "react";
import {
  Activity, ArrowLeftRight, BadgeCheck, Ban, BarChart3, CircleHelp, Clock3, RotateCcw, Sparkles, Target,
  WandSparkles, X,
} from "lucide-react";
import type { LineupPick, Player } from "./model";
import { money, resetEdits as resetPoolEdits, resetProjections as resetPoolProjections, SLOTS, updatePlayer as updatePlayerIn } from "./model";
import { useSolver } from "./useSolver";
import { Button } from "./components/ui/button";
import type { TopLineups } from "./snapshot";
import { PlayerPool } from "./components/PlayerPool";
import "./style.css";

export function Optimizer({ initialPlayers, recommendedIds, topLineups, onBack, onPlayersChange, onPoolChanged, onSolved, theme, onThemeChange }: { initialPlayers: Player[]; recommendedIds?: ReadonlySet<string>; topLineups?: TopLineups; onBack: () => void; onPlayersChange: (players: Player[]) => void; onPoolChanged: () => void; onSolved: (picks: LineupPick[]) => void; theme: "light" | "dark"; onThemeChange: () => void }) {

  const [players, setPlayers] = useState(initialPlayers);
  const [original] = useState(initialPlayers);
  const solver = useSolver(players, { onSolved });
  const { lineup, isStale, cancel: invalidateSolve } = solver;
  const searchRef = React.useRef<HTMLInputElement>(null);
  const lastSentPlayersRef = React.useRef(initialPlayers);
  // The marks always match the builder panel; an empty panel falls back to the pipeline's recommendation.
  const { selected, lineupLabel } = useMemo(() => lineup.length
    ? { selected: new Set(lineup.map(({ player }) => player.id)), lineupLabel: "Your lineup" as const }
    : { selected: new Set(recommendedIds), lineupLabel: recommendedIds?.size ? "Recommended lineup" as const : null }, [lineup, recommendedIds]);
  const activePlayers = players.filter((player) => !player.excluded);
  const currentSalary = lineup.reduce((sum, pick) => sum + pick.player.salary, 0);
  const currentPoints = lineup.reduce((sum, pick) => sum + pick.player.projection, 0);

  const updatePlayer = useCallback((id: string, update: Partial<Player>) => {
    invalidateSolve();
    onPoolChanged();
    setPlayers((current) => updatePlayerIn(current, id, update));
  }, [invalidateSolve, onPoolChanged]);
  const resetEdits = () => {
    onPoolChanged();
    setPlayers(resetPoolEdits(original));
    solver.reset();
  };
  const resetProjections = () => {
    invalidateSolve();
    onPoolChanged();
    setPlayers((current) => resetPoolProjections(current, original));
  };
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
        solver.toggleSolve();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  return <main className="app-shell">
    <header className="topbar"><a className="brand" href="#top" aria-label="Slate dashboard"><div className="brand-mark"><Activity size={18} strokeWidth={2.4} /></div><span>slate<span className="brand-dot">.</span></span></a><div className="topbar-right"><button className="theme-toggle" type="button" onClick={onThemeChange} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} aria-pressed={theme === "dark"}>{theme === "dark" ? "☼" : "☾"}<span>{theme === "dark" ? "Light" : "Dark"}</span></button></div></header>
    <div className="page-wrap" id="top">
      <section className="slate-header"><div><button className="back-link" onClick={onBack}>← Slate overview</button><h1>Customize lineup</h1><p>Explore the saved player pool and run a personal what-if solve.</p></div><div className="hero-actions"><button className="ghost-btn" onClick={resetEdits}><RotateCcw size={15} /> Reset edits</button><button className="secondary-btn" disabled={!players.some((player) => player.projection !== original.find((item) => item.id === player.id)?.projection)} onClick={resetProjections}><ArrowLeftRight size={15} /> Reset projections</button></div></section>
      <section className="slate-strip" aria-label="Slate details"><div className="strip-item"><span className="strip-icon"><BarChart3 size={16} /></span><div><span className="strip-label">PLAYER POOL</span><strong>{activePlayers.length} <small>players</small></strong></div></div><div className="strip-separator" /><div className="strip-item"><span className="strip-icon"><Clock3 size={16} /></span><div><span className="strip-label">SLATE TYPE</span><strong>Classic <small>DraftKings</small></strong></div></div><div className="strip-separator" /><div className="strip-item"><span className="strip-icon"><Target size={16} /></span><div><span className="strip-label">ROSTER</span><strong>8 <small>slots · $50k cap</small></strong></div></div></section>

      <section className="workspace-grid">
        <PlayerPool players={players} selected={selected} lineupLabel={lineupLabel} topLineups={topLineups} activeCount={activePlayers.length} searchRef={searchRef} onUpdatePlayer={updatePlayer} />

        <aside className="lineup-panel panel" aria-label="Lineup builder">
          <div className="panel-heading lineup-heading"><div><div className="section-overline">02 <span>/</span> PERSONAL BUILD</div><h2>Browser solve</h2></div></div>
          <div className="projection-card"><div className="projection-card-top"><span>PROJECTED POINTS</span><span className="projection-trend"><Activity size={13} /> CURRENT POOL</span></div><div className="projection-number">{lineup.length ? currentPoints.toFixed(1) : "—"}<span>pts</span></div><div className="projection-meter"><span style={{ width: `${Math.min(currentPoints / 300 * 100, 100)}%` }} /></div><div className="projection-scale"><span>0</span><span>{lineup.length ? `${lineup.length}/8 slots filled` : "Run a personal solve"}</span><span>300</span></div></div>
          <div className="salary-block"><div className="salary-label-row"><span>SALARY USED</span><strong className={currentSalary > 50000 ? "over-cap" : ""}>{money(currentSalary)} <small>/ {money(50000)}</small></strong></div><div className="salary-track"><span className={currentSalary > 50000 ? "over" : ""} style={{ width: `${Math.min(currentSalary / 50000 * 100, 100)}%` }} /></div><div className="salary-foot"><span>{currentSalary ? `${money(50000 - currentSalary)} remaining` : "Choose players to begin"}</span><span>{lineup.length}/8 players</span></div></div>
          <div className="roster-title"><span>ROSTER</span><span>PLAYER <i>·</i> SALARY</span></div><div className="roster-slots">{SLOTS.map((slot) => {
            const pick = lineup.find((item) => item.slot === slot);
            return <div className={`roster-slot ${pick ? "filled" : ""}`} key={slot}><div className={`slot-code slot-${slot.toLowerCase()}`}>{slot}</div>{pick ? <><div className="slot-player"><strong>{pick.player.name}</strong><span>{pick.player.team} · {pick.player.positions.join(" / ")}</span></div><div className="slot-stats"><strong>{money(pick.player.salary)}</strong><span>{pick.player.projection.toFixed(1)} pts</span></div></> : <div className="empty-slot"><span>Open roster slot</span><span>—</span></div>}</div>;
          })}</div>
          <div className="lineup-status" aria-live="polite">{solver.status === "solving" ? <><span className="spinner" /> HiGHS is building your lineup…</> : solver.status === "infeasible" ? <><Ban size={15} /> <span>{solver.message}</span></> : solver.status === "error" ? <><CircleHelp size={15} /> <span>{solver.message}</span></> : isStale ? <><span className="status-dot amber" /> Changes ready — optimize again to refresh.</> : lineup.length ? <><BadgeCheck size={15} /> Optimal build from this slate.</> : <><Sparkles size={15} /> Set your player pool, then run the optimizer.</>}</div>
          <Button variant="default" className={`solve-btn ${solver.status === "solving" ? "is-busy" : ""}`} onClick={solver.status === "solving" ? solver.cancel : solver.solve} aria-label={solver.status === "solving" ? "Cancel optimization" : "Optimize lineup"} aria-keyshortcuts="Meta+Enter Control+Enter">{solver.status === "solving" ? <><X size={17} /> Cancel solve</> : <><WandSparkles size={17} /> Optimize lineup <span>⌘ ↵</span></>}</Button>
          <div className="solver-foot"><span><span className="engine-dot" /> HiGHS · WebAssembly</span><span>Runs privately in your browser</span></div>
        </aside>
      </section>
      <footer className="page-footer"><span>PERSONAL OPTIMIZER <span className="footer-dot">/</span> PRIVATE IN THIS BROWSER</span><span>Personal edits never replace the snapshot recommendation.</span></footer>
    </div>
  </main>;
}


