// Throwaway: three structurally different slate destinations on /?variant=A|B|C.
// Verdict pending user selection; capture branch/issue pointer after selection.
import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, ArrowUpRight, Moon, Sun, Search, Check } from "lucide-react";
import { money } from "./model";
import type { SlateSnapshot } from "./snapshot";
import "./slate-prototype.css";

const directions = ["Lineup sheet", "Slate dispatch", "Workbench"];
export function SlatePrototype({ snapshot }: { snapshot: SlateSnapshot }) {
  const [variant, setVariant] = useState(() => new URLSearchParams(location.search).get("variant") || "A");
  const [theme, setTheme] = useState("light");
  const [tab, setTab] = useState("lineup");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const index = Math.max(0, ["A", "B", "C"].indexOf(variant));
  const cycle = (step: number) => {
    const next = ["A", "B", "C"][(index + step + 3) % 3];
    const url = new URL(location.href); url.searchParams.set("variant", next);
    history.replaceState(null, "", url); setVariant(next); setNotice("");
  };
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.target as HTMLElement).closest("input,textarea,select,[contenteditable]")) return;
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") { event.preventDefault(); cycle(event.key === "ArrowLeft" ? -1 : 1); }
    };
    const pop = () => setVariant(new URLSearchParams(location.search).get("variant") || "A");
    window.addEventListener("keydown", key); window.addEventListener("popstate", pop);
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("popstate", pop); };
  });
  const totals = <div className="proto-totals"><div><strong>{snapshot.recommendation.points.toFixed(1)}</strong><span>Projected points</span></div><div><strong>{money(snapshot.recommendation.salary)}</strong><span>of {money(snapshot.slate.salaryCap)} salary</span></div><div><strong>{money(snapshot.slate.salaryCap - snapshot.recommendation.salary)}</strong><span>Remaining</span></div></div>;
  const roster = <div className="proto-roster"><div className="proto-roster-heading"><span>Roster</span><span>Salary</span><span>Points</span></div>{snapshot.recommendation.picks.map(({ slot, player }) => <div className="proto-player" key={slot}><span className="proto-slot">{slot}</span><div className="proto-name"><strong>{player.name}</strong><span>{player.team} · {player.positions.join(" / ")}</span></div><span>{money(player.salary)}</span><strong>{player.projection.toFixed(1)}</strong></div>)}</div>;
  const customize = () => { setVariant("C"); const url = new URL(location.href); url.searchParams.set("variant", "C"); history.replaceState(null, "", url); setTab("players"); };
  const actions = <div className="proto-actions"><button className="proto-primary" onClick={customize}>Explore alternatives <ArrowUpRight size={17} /></button><button onClick={() => setNotice("Lineup ready to copy — preview only.")}>Copy lineup</button></div>;
  return <main className={`slate-prototype proto-${variant}`} data-prototype-theme={theme}>
    <header className="proto-top"><a href="?variant=A" className="proto-brand">slate<span> / </span><small>NBA</small></a><button onClick={() => setTheme(theme === "light" ? "dark" : "light")}>{theme === "light" ? <Moon size={17} /> : <Sun size={17} />}{theme === "light" ? "Dark" : "Light"}</button></header>
    <div className="proto-sample">Synthetic slate · display exploration only · source freshness unavailable</div>
    {variant === "A" && <article className="proto-sheet"><div className="proto-sheet-title"><p>DraftKings · Classic</p><h1>Your lineup, <br />at a glance.</h1><p>{snapshot.slate.name} <span className="proto-dot">·</span> {snapshot.players.length} players in pool</p></div><section className="proto-sheet-lineup"><div className="proto-section-title"><h2>Recommended lineup</h2><span>8 of 8 slots</span></div>{totals}{roster}{actions}</section><footer className="proto-source"><strong>Behind this lineup</strong><span>{snapshot.source.name} · {snapshot.metric}. This recommendation stays fixed while you explore alternatives.</span></footer></article>}
    {variant === "B" && <article className="proto-dispatch"><aside className="proto-dispatch-margin"><span className="proto-issue">Slate dispatch</span><p>NBA / Classic</p><div className="proto-dispatch-line" /><p>Recommendation<br />and context,<br />in one read.</p></aside><div className="proto-dispatch-body"><p className="proto-byline"><span className="proto-avatar">s</span> Slate <span>· {snapshot.slate.name}</span></p><h1>Here’s the lineup<br />to start with.</h1><p className="proto-lede">{snapshot.recommendation.points.toFixed(1)} projected points. {money(snapshot.recommendation.salary)} in salary. All eight roster spots filled.</p><div className="proto-dispatch-note"><strong>Illustrative update · synthetic comparison</strong><p>Austin Reaves replaces Tyrese Maxey at PG. The earlier sample totaled $52,300 and 264.4 points; this lineup brings salary within the $50,000 cap at 254.3 points.</p></div><p className="proto-reading">Start with the recommendation below, then explore the player pool if you want a different combination.</p><section><div className="proto-section-title"><h2>The recommendation</h2><span>{money(snapshot.slate.salaryCap - snapshot.recommendation.salary)} left</span></div>{roster}{actions}</section><footer className="proto-source"><span>{snapshot.source.name} · {snapshot.metric}</span></footer></div></article>}
    {variant === "C" && <div className="proto-workbench"><div className="proto-work-heading"><div><p>DraftKings · Classic</p><h1>{snapshot.slate.name}</h1></div><span>Personal workspace</span></div><nav className="proto-mobile-tabs"><button className={tab === "lineup" ? "active" : ""} onClick={() => setTab("lineup")}>Lineup · 8 players</button><button className={tab === "players" ? "active" : ""} onClick={() => setTab("players")}>Explore · {snapshot.players.length} players</button></nav><div className="proto-work-grid"><section className={`proto-work-lineup ${tab === "lineup" ? "is-active" : ""}`}><div className="proto-section-title"><h2>Recommended lineup</h2><span>8 / 8</span></div>{totals}{roster}<p className="proto-work-help">Select players in the pool to sketch your preferences. This preview does not run a solve.</p></section><section className={`proto-pool ${tab === "players" ? "is-active" : ""}`}><div className="proto-section-title"><h2>Explore players</h2><span>{selected.length} preferred</span></div><label className="proto-search"><Search size={18} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Find a player or team" /></label><div className="proto-pool-heading"><span>Player</span><span>Salary</span><span>Points</span></div>{snapshot.players.filter(player => `${player.name} ${player.team}`.toLowerCase().includes(query.toLowerCase())).sort((a,b) => b.projection-a.projection).map(player => <button key={player.id} className={`proto-pool-row ${selected.includes(player.id) ? "preferred" : ""}`} onClick={() => setSelected(current => current.includes(player.id) ? current.filter(id => id !== player.id) : [...current,player.id])}><span className="proto-prefer">{selected.includes(player.id) ? <Check size={16} /> : "+"}</span><span className="proto-name"><strong>{player.name}</strong><span>{player.team} · {player.positions.join(" / ")}</span></span><span>{money(player.salary)}</span><strong>{player.projection.toFixed(1)}</strong></button>)}</section></div></div>}
    {notice && <div role="status" className="proto-toast">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}
    <div className="proto-switcher"><button aria-label="Previous direction" onClick={() => cycle(-1)}><ArrowLeft size={20} /></button><div><strong>{variant} · {directions[index]}</strong><span>Prototype · {theme} · synthetic · {selected.length} preferred</span></div><button aria-label="Next direction" onClick={() => cycle(1)}><ArrowRight size={20} /></button></div>
  </main>;
}
