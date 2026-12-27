import { formatDate, formatDateTime, freshness } from "./nba";
import type { SlateSnapshot } from "./snapshot";
import { SlateDetails } from "./SlateDetails";

export function NbaSlateDetails({ snapshot, synthetic, imported, leftOut, open, onToggle, onImport, onClear }: {
  snapshot: SlateSnapshot; synthetic: boolean; imported: boolean; leftOut: boolean; open: boolean; onToggle: (open: boolean) => void; onImport: () => void; onClear: () => void;
}) {
  const age = synthetic ? null : freshness(snapshot.source.updatedAt, Date.now());
  /** Aging data has no banner, so its advice sits with the update time it is about. */
  const aging = age?.level === "warning" && !age.banner ? age.advice : null;
  return <SlateDetails sport="NBA" top={snapshot.topLineups?.count} leftOut={leftOut} open={open} onToggle={onToggle}
    facts={[
      ["Slate", synthetic ? snapshot.slate.contestType : `${snapshot.slate.contestType} · ${formatDate(snapshot.slate.date)}`],
      // A file's own name says which one was picked.
      ...(imported ? [["Slate name", snapshot.slate.name] as [string, string]] : []),
      ["Source", snapshot.source.name],
      ["Projection", snapshot.metric],
      ["Last update", synthetic ? "Not available" : formatDateTime(snapshot.source.updatedAt), aging],
      ["Pool size", `${snapshot.players.length} players`],
    ]}>
    <button type="button" className="nba-import" onClick={onImport}>Import snapshot</button>
    <button type="button" className="nba-quiet" onClick={onClear}>{synthetic ? "Hide example data" : "Clear imported snapshot"}</button>
  </SlateDetails>;
}
