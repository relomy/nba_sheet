import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { Activity, ArrowDownToLine, ArrowUpRight, Check, Clock3, Copy, FileUp, Moon, Sun } from "lucide-react";
import { Optimizer } from "./Optimizer";
import { NflView } from "./NflView";
import { slate } from "./slate";
import { money, type LineupPick, type Player } from "./model";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";
import { restorePersonalState, savePersonalState } from "./personal-state";
import { fetchSnapshot, syntheticSlate, type PublishedSnapshot } from "./snapshot-loader";
import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import "./style.css";

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "America/New_York" }).format(new Date(value));
}

function exportCsv(picks: LineupPick[]): string {
  return ["Slot,Player,Team,Eligibility,Salary,Projection", ...picks.map(({ slot, player }) => [slot, player.name, player.team, player.positions.join("/"), player.salary, player.projection].map((value) => `"${String(value).replaceAll('"', '""')}"`).join(","))].join("\n");
}

/** What the user has done with the example, so a late response can't undo it. */
type UserActivity = "none" | "optimizing" | "replaced";

function App({ publishedSnapshot }: { publishedSnapshot: Promise<PublishedSnapshot> }) {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      const saved = localStorage.getItem("baseline-theme");
      return saved === "light" || saved === "dark" ? saved : matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    } catch { return "light"; }
  });
  const [snapshot, setSnapshot] = useState<SlateSnapshot | null>(syntheticSlate);
  const [players, setPlayers] = useState<Player[]>(() => restorePersonalState(syntheticSlate, localStorage));
  const [route, setRoute] = useState<"overview" | "customize">("overview");
  const [view, setView] = useState<"nba" | "nfl">("nba");
  const [nflOpened, setNflOpened] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [customLineup, setCustomLineup] = useState<LineupPick[] | null>(null);
  const fileRef = React.useRef<HTMLInputElement>(null);
  const userActivity = React.useRef<UserActivity>("none");
  const [newerAvailable, setNewerAvailable] = useState(false);
  const recordActivity = (activity: Exclude<UserActivity, "none">) => {
    // Replacing the example is final: opening the optimizer afterwards doesn't make it the example again.
    if (userActivity.current !== "replaced") userActivity.current = activity;
    if (activity === "replaced") setNewerAvailable(false);
  };
  /** Puts a snapshot on screen, whether the user imported it or the late fetch delivered it. */
  const showSnapshot = useCallback((next: SlateSnapshot) => {
    setSnapshot(next);
    setPlayers(restorePersonalState(next, localStorage));
    setCustomLineup(null);
    setRoute("overview");
    setError("");
  }, []);

  useEffect(() => {
    let ignore = false;
    void publishedSnapshot.then((result) => {
      if (ignore) return;
      // The branches differ on purpose: a swap would discard optimizer work, while a failure notice changes
      // nothing and stays true for as long as the example is what the user is working with.
      switch (result.status) {
        case "loaded":
          // Never swap under an active user: tell them instead, and a reload picks it up.
          if (userActivity.current === "none") showSnapshot(result.snapshot);
          else if (userActivity.current === "optimizing") setNewerAvailable(true);
          break;
        case "failed":
          // Never displaces an error the user's own action raised.
          if (userActivity.current !== "replaced") setError((current) => current || result.notice);
          break;
        case "unpublished":
          break; // Nothing uploaded yet, so the example is the right thing to show.
      }
    });
    return () => { ignore = true; };
  }, [publishedSnapshot, showSnapshot]);

  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem("baseline-theme", theme); } catch { /* Theme still applies for this session. */ } }, [theme]);
  useEffect(() => {
    if (!snapshot) return;
    try { savePersonalState(snapshot, players, localStorage); } catch { /* Browser privacy settings may disable local storage. */ }
  }, [snapshot, players]);

  const isSynthetic = snapshot?.snapshotId.startsWith("synthetic-") ?? false;
  const baseline = snapshot?.recommendation.picks ?? [];
  const recommendedIds = useMemo(() => new Set(snapshot?.recommendation.picks.map(({ player }) => player.id)), [snapshot]);
  const sourceAgeHours = snapshot && !isSynthetic ? (Date.now() - Date.parse(snapshot.source.updatedAt)) / 3_600_000 : null;
  const freshness = sourceAgeHours === null ? null : sourceAgeHours < -0.1 ? "Source time is ahead" : sourceAgeHours > 24 ? `Stale · ${Math.floor(sourceAgeHours / 24)}d old` : sourceAgeHours > 6 ? `Aging · ${Math.round(sourceAgeHours)}h old` : sourceAgeHours >= 1 ? `Updated ${Math.floor(sourceAgeHours)}h ago` : `Updated ${Math.max(1, Math.floor(sourceAgeHours * 60))}m ago`;
  const onPlayersChange = useCallback((next: Player[]) => setPlayers(next), []);
  const onSolved = useCallback((picks: LineupPick[]) => setCustomLineup(picks.length ? picks : null), []);
  const onPoolChanged = useCallback(() => setCustomLineup(null), []);
  const onThemeChange = useCallback(() => setTheme((value) => value === "dark" ? "light" : "dark"), []);

  const loadSnapshot = (value: unknown) => {
    try {
      const next = parseSnapshot(value);
      recordActivity("replaced");
      showSnapshot(next);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not read this snapshot.");
    }
  };

  const importFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try { loadSnapshot(JSON.parse(await file.text())); } catch { setError("This file is not valid snapshot JSON."); }
  };

  const openOptimizer = () => {
    recordActivity("optimizing");
    setRoute("customize");
  };

  const clearSnapshot = () => {
    recordActivity("replaced");
    setSnapshot(null);
    setPlayers(slate);
    setCustomLineup(null);
    setError("");
  };

  const copyLineup = async (picks: LineupPick[]) => {
    const text = picks.map(({ slot, player }) => `${slot}\t${player.name}\t${player.team}\t${player.positions.join("/")}\t${money(player.salary)}\t${player.projection.toFixed(1)}`).join("\n");
    try { await navigator.clipboard.writeText(`Slot\tPlayer\tTeam\tEligible\tSalary\tProjection\n${text}`); setCopied(true); setTimeout(() => setCopied(false), 1600); }
    catch { setError("Clipboard access was blocked. Use Export CSV to save the lineup."); }
  };

  const downloadLineup = (picks: LineupPick[], filename: string) => {
    const blob = new Blob([exportCsv(picks)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a"); link.href = url; link.download = filename; link.click(); URL.revokeObjectURL(url);
  };

  // Both routes render it first, so its appearance never remounts the page beside it.
  const updateNotice = newerAvailable && <div className="update-notice" role="status">A newer snapshot is available, reload to load it.</div>;

  if (route === "customize") return <>{updateNotice}<Optimizer initialPlayers={players} recommendedIds={recommendedIds} topLineups={snapshot?.topLineups} onBack={() => setRoute("overview")} onPlayersChange={onPlayersChange} onPoolChanged={onPoolChanged} onSolved={onSolved} theme={theme} onThemeChange={onThemeChange} /></>;

  return <>{updateNotice}<main className="app-shell">
    <header className="topbar"><a className="brand" href="#top"><div className="brand-mark"><Activity size={18} /></div><span>slate<span className="brand-dot">.</span></span></a><div className="topbar-right"><button className="theme-toggle" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>{theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}<span>{theme === "dark" ? "Light" : "Dark"}</span></button></div></header>
    <div className="page-wrap" id="top">
      <div className="view-switch" role="group" aria-label="Sport">{(["nba", "nfl"] as const).map((name) => <button key={name} aria-pressed={view === name} onClick={() => { setView(name); if (name === "nfl") setNflOpened(true); }}>{name.toUpperCase()}</button>)}</div>
      {nflOpened && <div hidden={view !== "nfl"}><NflView /></div>}
      <div hidden={view !== "nba"}>
      <section className="slate-header overview-header"><div><div className="eyebrow"><span className="eyebrow-rule" /> NBA <span className="eyebrow-sep">/</span> DRAFTKINGS</div><h1>{snapshot?.slate.name ?? "Slate overview"}</h1><p>{isSynthetic ? "Classic · synthetic example" : snapshot ? `${snapshot.slate.contestType} · ${formatDate(snapshot.slate.date)} · ${snapshot.metric}` : "A recommendation-first home for your saved slate."}</p></div><div className="overview-actions"><button className="secondary-btn" onClick={() => fileRef.current?.click()}><FileUp size={15} /> Import snapshot</button><input ref={fileRef} type="file" accept="application/json,.json" hidden onChange={importFile} /></div></section>
      <section className={`snapshot-notice ${isSynthetic || !snapshot ? "notice-sample" : ""}`}>
        <div className="notice-icon"><Activity size={17} /></div><div className="notice-copy"><strong>{isSynthetic ? "Synthetic example snapshot" : snapshot ? "Saved pipeline snapshot" : "No published snapshot loaded"}</strong><span>{isSynthetic ? "Example players and recommendation only. This is not a live slate or a published pipeline result." : snapshot ? `${snapshot.source.name} · ${snapshot.players.length} pool players · ${snapshot.recommendation.picks.length}/8 recommended slots` : "Import a saved recommendation with its matching player pool to see the real pipeline output here."}</span></div>
        <div className={`freshness ${sourceAgeHours !== null && sourceAgeHours > 24 ? "stale" : ""}`}>{isSynthetic || !snapshot ? <><span className="status-dot" /> DEMO DATA</> : <><Clock3 size={14} /> {freshness} · {formatDate(snapshot.source.updatedAt)}</>}</div>
      </section>
      {error && <div className="import-error" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}

      <div className="overview-grid">
        <section className="panel recommendation-panel">
          <div className="panel-heading recommendation-heading"><div><div className="section-overline">01 <span>/</span> {isSynthetic ? "SYNTHETIC EXAMPLE" : snapshot ? "SAVED SNAPSHOT" : "NO SNAPSHOT"}</div><h2>{isSynthetic ? "Example lineup" : "Recommended lineup"} {isSynthetic && <span className="example-pill">EXAMPLE</span>}</h2></div>{snapshot && <span className="metric-pill">{snapshot.metric}</span>}</div>
          {snapshot ? <>
            <div className="baseline-summary"><div><strong>{snapshot.recommendation.points.toFixed(1)}</strong><span>projected points</span></div><div><strong>{money(snapshot.recommendation.salary)}</strong><span>salary · {money(snapshot.slate.salaryCap)} cap</span></div><div><strong>{snapshot.players.length}</strong><span>players in source pool</span></div></div>
            <div className="baseline-list">{baseline.map(({ slot, player }) => <div className="baseline-row" key={slot}><span className="slot-code">{slot}</span><span className="team-mark" aria-label={player.team}>{player.team}</span><div className="baseline-player"><strong>{player.name}</strong><span>{player.positions.join(" / ")}</span></div><div className="baseline-values"><strong>{money(player.salary)}</strong><span>{player.projection.toFixed(1)} pts</span></div></div>)}</div>
            <div className="recommendation-actions"><button className="primary-action" onClick={openOptimizer}><ArrowUpRight size={16} /> Customize this slate</button><button className="outline-action" onClick={() => void copyLineup(baseline)}>{copied ? <Check size={15} /> : <Copy size={15} />} {copied ? "Copied" : "Copy lineup"}</button><button className="outline-action" onClick={() => downloadLineup(baseline, "recommended-lineup.csv")}><ArrowDownToLine size={15} /> Export CSV</button></div>
            <p className="baseline-note">{isSynthetic ? "This example is for trying the display and optimizer only; it is not pipeline output." : "The imported recommendation stays fixed for comparison. Your pool edits and browser solve are personal and local to this snapshot."}</p>
          </> : <div className="no-baseline"><div className="empty-mark"><Activity size={18} /></div><strong>Recommendation unavailable</strong><p>The sample player pool is for exploring the optimizer. No published lineup or source timestamps are included.</p><button className="secondary-btn" onClick={() => loadSnapshot(syntheticExample)}>Preview synthetic recommendation example</button></div>}
        </section>
        <aside className="panel context-panel"><div className="section-overline">02 <span>/</span> SLATE DETAILS</div><h2>Data at a glance</h2><div className="detail-list"><div><span>Source</span><strong>{snapshot?.source.name ?? "Not connected"}</strong></div><div><span>Projection metric</span><strong>{snapshot?.metric ?? "Not available"}</strong></div><div><span>Source update</span><strong>{snapshot && !isSynthetic ? formatDate(snapshot.source.updatedAt) : "Not available"}</strong></div><div><span>Player pool</span><strong>{snapshot ? `${snapshot.players.length} players` : `${slate.length} sample players`}</strong></div><div><span>Slate salary cap</span><strong>{money(snapshot?.slate.salaryCap ?? 50000)}</strong></div></div>
          <div className="context-callout">{snapshot && !isSynthetic ? sourceAgeHours! < -0.1 ? "The source timestamp is ahead of this device clock; freshness could not be established." : sourceAgeHours! > 24 ? "This snapshot's source timestamp is over 24 hours old. Verify the slate before using it." : sourceAgeHours! > 6 ? "The source timestamp is several hours old. Check for late news before relying on it." : "The source timestamp is recent. Confirm player availability before making decisions." : "Use Import snapshot to load a pipeline export. The browser does not publish results."}</div>
          {snapshot && <button className="text-action" onClick={clearSnapshot}>{isSynthetic ? "Hide example recommendation" : "Clear imported snapshot"}</button>}
        </aside>
      </div>
      {customLineup && snapshot && <section className="panel compare-panel"><div className="panel-heading"><div><div className="section-overline">03 <span>/</span> PERSONAL COMPARISON</div><h2>Published recommendation vs. your solve</h2></div><button className="outline-action" onClick={() => void copyLineup(customLineup)}><Copy size={15} /> Copy personal lineup</button></div><div className="compare-summary"><div><span>Published</span><strong>{snapshot.recommendation.points.toFixed(1)} pts</strong></div><div><span>Personal browser solve</span><strong>{customLineup.reduce((sum, pick) => sum + pick.player.projection, 0).toFixed(1)} pts</strong></div><div><span>Point difference</span><strong>{(customLineup.reduce((sum, pick) => sum + pick.player.projection, 0) - snapshot.recommendation.points).toFixed(1)} pts</strong></div></div><p>The published lineup remains unchanged. This solve uses your current local locks, exclusions, and projection edits.</p></section>}
      </div>
      <footer className="page-footer"><span>SLATE <span className="footer-dot">/</span> RECOMMENDATION + PERSONAL WORKSPACE</span><span>Local browser state · No DraftKings upload connection</span></footer>
    </div>
  </main></>;
}

const root = createRoot(document.getElementById("root")!);
const prototypeEnabled = import.meta.env.DEV && /^[ABC]$/.test(new URLSearchParams(location.search).get("variant") ?? "");
if (prototypeEnabled) {
  void import("./SlatePrototype").then(({ SlatePrototype }) => {
    root.render(<React.StrictMode><SlatePrototype snapshot={syntheticSlate} /></React.StrictMode>);
  });
} else {
  root.render(<React.StrictMode><App publishedSnapshot={fetchSnapshot()} /></React.StrictMode>);
}
if (import.meta.hot) import.meta.hot.dispose(() => root.unmount());
