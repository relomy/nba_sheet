import type { NflFile } from "./nfl";
import type { NflSlate } from "./nfl-lineup";
import { OpenOn } from "./OpenOn";

export type NflStamp = Pick<NflFile, "time" | "timeKind">;

export const stampText = (time: string) => `${new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York" }).format(new Date(time))} ET`;

export function NflSlateDetails({ slate, stamp, example, open, onToggle }: {
  slate: NflSlate; stamp: NflStamp; example: boolean; open: boolean; onToggle: (open: boolean) => void;
}) {
  const facts: [string, string][] = [
    ["Slate", slate.contest === "nfl-showdown" ? `Showdown · ${slate.label}` : slate.label],
    ["Source", example ? "Example data" : "ETR"],
    [stamp.timeKind === "etr_updated_at" ? "ETR updated" : "Fetched", stampText(stamp.time)],
    ["Pool size", `${slate.players.length} players`],
  ];
  return <details className="nba-details" open={open} onToggle={(event) => onToggle(event.currentTarget.open)}>
    <summary>Slate details</summary>
    <dl>{facts.map(([term, value]) => <div key={term}><dt>{term}</dt><dd>{value}</dd></div>)}</dl>
    <OpenOn sport="NFL" />
  </details>;
}
