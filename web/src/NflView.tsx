import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { formatNfl, NFL_COLUMNS, NFL_LABELS, nflSlates, slateOf, sortNfl, type NflColumn, type NflFile, type NflPlayer, type NflSource } from "./nfl";
import { shortMoney } from "./model";
import { fetchNfl, type PublishedNfl } from "./nfl-loader";
import "./nfl.css";

const SOURCES: NflSource[] = ["main", "showdown"];

function ageText(time: string, kind: "etr_updated_at" | "fetched_at"): string {
  const stamp = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York" }).format(new Date(time));
  const hours = Math.max(0, (Date.now() - Date.parse(time)) / 3_600_000);
  const age = hours < 1 ? `${Math.max(1, Math.floor(hours * 60))}m ago` : hours < 48 ? `${Math.floor(hours)}h ago` : `${Math.floor(hours / 24)}d ago`;
  return `${kind === "etr_updated_at" ? "ETR updated" : "Fetched by us"} ${stamp} ET · ${age}`;
}

function Cell({ column, player }: { column: NflColumn; player: NflPlayer }) {
  const raw = player[column.key];
  const value = formatNfl(raw, column.format);
  if (column.key !== "player") {
    const className = `${column.wide ? "nfl-wide " : ""}${column.format === "text" ? "" : "nfl-num"}`;
    // Money shows in full on desktop and in thousands on phones; the CSS shows one of the two. Blank stays blank.
    if (column.format === "money" && typeof raw === "number") return <td className={className}><span className="money-full">{value}</span><span className="money-short">{shortMoney(raw)}</span></td>;
    return <td className={className}>{value}</td>;
  }
  const meta = [player.position, player.team, player.opponent ? `vs ${player.opponent}` : null].filter(Boolean).join(" · ");
  return <td><div className="nfl-player"><span className="nfl-name">{value}</span><span className="nfl-meta">{meta}</span></div></td>;
}

function NflTable({ source, file }: { source: NflSource; file: NflFile }) {
  const columns = NFL_COLUMNS[source];
  const slates = useMemo(() => nflSlates(file.players), [file]);
  const [slate, setSlate] = useState(slates[0] ?? "");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: string; direction: "asc" | "desc" }>({ key: "projection", direction: "desc" });
  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const shown = file.players.filter((player) => (source === "main" || slateOf(player) === slate) && String(player.player).toLowerCase().includes(needle));
    return sortNfl(shown, sort.key, sort.direction);
  }, [file, source, slate, query, sort]);
  const toggle = (key: string) => setSort((current) => ({ key, direction: current.key === key && current.direction === "desc" ? "asc" : "desc" }));
  return <>
    <div className="nfl-toolbar">
      <label className="nfl-search"><Search size={14} /><input type="search" aria-label="Search NFL players" placeholder="Search players" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      {source === "showdown" && slates.length > 0 && <label className="nfl-slate">Slate <select value={slate} onChange={(event) => setSlate(event.target.value)}>{slates.map((name) => <option key={name} value={name}>{name || "No slate"}</option>)}</select></label>}
      <span className="nfl-age">{ageText(file.time, file.timeKind)}</span>
    </div>
    <div className="nfl-scroll"><table className="nfl-table">
      <thead><tr>{columns.map((column) => <th key={column.key} className={column.wide ? "nfl-wide" : ""} aria-sort={sort.key === column.key ? (sort.direction === "asc" ? "ascending" : "descending") : "none"}>
        <button aria-label={column.label} onClick={() => toggle(column.key)}>{column.short ? <><span className="nfl-label-full">{column.label}</span><span className="nfl-label-short">{column.short}</span></> : column.label}{sort.key === column.key && (sort.direction === "asc" ? <ArrowUp size={10} /> : <ArrowDown size={10} />)}</button></th>)}</tr></thead>
      <tbody>{rows.map((player, index) => <tr key={`${player.player}-${player.slate ?? ""}-${index}`}>{columns.map((column) => <Cell key={column.key} column={column} player={player} />)}</tr>)}</tbody>
    </table></div>
    <div className="nfl-count">{rows.length} of {source === "main" ? file.players.length : file.players.filter((player) => slateOf(player) === slate).length} players</div>
  </>;
}

/** Loads and shows both NFL sources, independent of the NBA page around it. */
export function NflView() {
  const [source, setSource] = useState<NflSource>("main");
  const [results, setResults] = useState<Partial<Record<NflSource, PublishedNfl>>>({});
  const mounted = useRef(true);
  const load = useCallback((name: NflSource) => {
    setResults((current) => ({ ...current, [name]: undefined }));
    void fetchNfl(name).then((result) => { if (mounted.current) setResults((current) => ({ ...current, [name]: result })); });
  }, []);
  useEffect(() => {
    mounted.current = true;
    for (const name of SOURCES) load(name);
    return () => { mounted.current = false; };
  }, [load]);
  const result = results[source];
  return <section className="nfl-view" aria-label="NFL projections">
    <div className="nfl-heading"><div><div className="eyebrow"><span className="eyebrow-rule" /> NFL <span className="eyebrow-sep">/</span> DRAFTKINGS</div><h1>ETR projections</h1></div>
      <div className="nfl-tabs" role="group" aria-label="NFL slate type">{SOURCES.map((name) => <button key={name} aria-pressed={source === name} onClick={() => setSource(name)}>{NFL_LABELS[name]}</button>)}</div></div>
    {result?.status === "example" && <div className="nfl-banner" role="status">Example data. Made-up players for the local dev server, not ETR's projections.</div>}
    {!result && <p className="nfl-state" role="status">Loading {NFL_LABELS[source]} projections…</p>}
    {result?.status === "unpublished" && <p className="nfl-state" role="status">No NFL {NFL_LABELS[source]} projections have been uploaded yet.</p>}
    {result?.status === "failed" && <div className="nfl-state"><span role="alert">{result.notice}</span> <button onClick={() => load(source)}>Retry</button></div>}
    {(result?.status === "loaded" || result?.status === "example") && <NflTable key={source} source={source} file={result.file} />}
  </section>;
}
