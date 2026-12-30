import type { Freshness } from "./etr-freshness";
import { formatDate } from "./nba";
import type { SlateSnapshot } from "./snapshot";
import { SlateDetails } from "./SlateDetails";

export function NbaSlateDetails({ snapshot, synthetic, imported, leftOut, fresh, asked, onAsked, open, onToggle, onImport, onClear }: {
  snapshot: SlateSnapshot; synthetic: boolean; imported: boolean; leftOut: boolean; fresh?: Freshness; asked: boolean; onAsked: () => void; open: boolean; onToggle: (open: boolean) => void; onImport: () => void; onClear: () => void;
}) {
  return <SlateDetails sport="NBA" top={snapshot.topLineups?.count} leftOut={leftOut} fresh={fresh} asked={asked} onAsked={onAsked} open={open} onToggle={onToggle}
    facts={[
      ["Slate", synthetic ? snapshot.slate.contestType : `${snapshot.slate.contestType} · ${formatDate(snapshot.slate.date)}`],
      // A file's own name says which one was picked.
      ...(imported ? [["Slate name", snapshot.slate.name] as [string, string]] : []),
      ["Source", snapshot.source.name],
      ["Projection", snapshot.metric],
      // Real data has these times in the timeline.
      ...(synthetic ? [["Last update", "Not available"] as [string, string]] : []),
      ["Pool size", `${snapshot.players.length} players`],
    ]}>
    <button type="button" className="nba-import" onClick={onImport}>Import snapshot</button>
    <button type="button" className="nba-quiet" onClick={onClear}>{synthetic ? "Hide example data" : "Clear imported snapshot"}</button>
  </SlateDetails>;
}
