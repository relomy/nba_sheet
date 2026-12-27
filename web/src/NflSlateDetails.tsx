import type { NflFile } from "./nfl";
import type { NflSlate } from "./nfl-lineup";
import { SlateDetails } from "./SlateDetails";

export type NflStamp = Pick<NflFile, "time" | "timeKind">;

export const stampText = (time: string) => `${new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York" }).format(new Date(time))} ET`;

export function NflSlateDetails({ slate, stamp, example, leftOut, open, onToggle }: {
  slate: NflSlate; stamp: NflStamp; example: boolean; leftOut: boolean; open: boolean; onToggle: (open: boolean) => void;
}) {
  const facts: [string, string][] = [
    ["Slate", slate.contest === "nfl-showdown" ? `Showdown · ${slate.label}` : slate.label],
    ["Source", example ? "Example data" : "ETR"],
    [stamp.timeKind === "etr_updated_at" ? "ETR updated" : "Fetched", stampText(stamp.time)],
    ["Pool size", `${slate.players.length} players`],
  ];
  const ranges = slate.rows.some((row) => typeof row.floor === "number" && typeof row.ceiling === "number");
  return <SlateDetails sport="NFL" facts={facts} ranges={ranges} captains={slate.contest === "nfl-showdown"} leftOut={leftOut} open={open} onToggle={onToggle} />;
}
