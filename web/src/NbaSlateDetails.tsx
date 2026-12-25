import { formatDate, formatDateTime, freshness } from "./nba";
import type { SlateSnapshot } from "./snapshot";
import { OpenOn } from "./OpenOn";

export function NbaSlateDetails({ snapshot, synthetic, open, onToggle, onImport, onClear }: {
  snapshot: SlateSnapshot; synthetic: boolean; open: boolean; onToggle: (open: boolean) => void; onImport: () => void; onClear: () => void;
}) {
  const facts: [string, string][] = [
    ["Slate", synthetic ? snapshot.slate.contestType : `${snapshot.slate.contestType} · ${formatDate(snapshot.slate.date)}`],
    ["Source", snapshot.source.name],
    ["Projection metric", snapshot.metric],
    ["Last update", synthetic ? "Not available" : formatDateTime(snapshot.source.updatedAt)],
    ["Pool size", `${snapshot.players.length} players`],
  ];
  const age = synthetic ? null : freshness(snapshot.source.updatedAt, Date.now());
  /** Aging data has no banner, so its advice sits with the update time it is about. */
  const aging = age?.level === "warning" && !age.banner ? age.advice : null;
  const note = age ? age.advice : "Example players and recommendation only. This is not a live slate or a published pipeline result.";
  return <details className="nba-details" open={open} onToggle={(event) => onToggle(event.currentTarget.open)}>
    <summary>Slate details</summary>
    <dl>{facts.map(([term, value]) => <div key={term}><dt>{term}</dt><dd>{value}</dd>{aging && term === "Last update" && <dd className="nba-advice">{aging}</dd>}</div>)}</dl>
    {!aging && <p className="nba-status">{note}</p>}
    <button type="button" className="nba-wide" onClick={onImport}>Import snapshot</button>
    <button type="button" className="nba-link" onClick={onClear}>{synthetic ? "Hide example data" : "Clear imported snapshot"}</button>
    <OpenOn sport="NBA" />
  </details>;
}
