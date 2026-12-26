import type { NflSource } from "./nfl";

/** A phone column: the first key is on top and sorts from the header; the rest are stacked beneath. */
export type NflGroup = { id: "salary" | "proj" | "value" | "ceiling" | "own"; label: string; keys: string[]; sub?: string };

export const OWNERSHIP_KEYS = new Set(["total_own", "cpt_own"]);

export function phoneGroups(source: NflSource, sortKey: string, showOwnership: boolean): NflGroup[] {
  const value: NflGroup = { id: "value", label: "Value", keys: ["points_per_1k"], sub: "/$1K" };
  if (source === "main") {
    const range = sortKey === "floor" || sortKey === "ceiling" ? sortKey : "range";
    return [
      { id: "salary", label: "Salary", keys: ["salary"] },
      { id: "proj", label: "Proj", keys: ["projection", "floor", "ceiling"], sub: range },
      value,
      { id: "own", label: "Own", keys: ["small_own", "large_own"], sub: "large" },
    ];
  }
  if (source === "mini") {
    return [
      { id: "salary", label: "Salary", keys: ["salary"] },
      { id: "proj", label: "Proj", keys: ["projection", "ceiling"], sub: "ceil" },
      value,
      { id: "own", label: "Own", keys: ["own"] },
    ];
  }
  const own: NflGroup = { id: "own", label: "Own", keys: ["total_own", "cpt_own"], sub: "CPT" };
  return [
    { id: "salary", label: "Salary", keys: ["salary", "cpt_salary"], sub: "CPT" },
    { id: "proj", label: "Proj", keys: ["projection", "cpt_projection"], sub: "CPT" },
    value,
    { id: "ceiling", label: showOwnership ? "Ceil" : "Ceiling", keys: ["ceiling"] },
    ...(showOwnership ? [own] : []),
  ];
}

export const SORT_OPTIONS: Record<NflSource, [key: string, label: string][]> = {
  main: [
    ["projection", "Projection"], ["salary", "Salary"], ["points_per_1k", "Points per $1K"],
    ["small_own", "Ownership, small field"], ["large_own", "Ownership, large field"],
    ["floor", "Floor"], ["ceiling", "Ceiling"], ["player", "Player"],
  ],
  mini: [
    ["projection", "Projection"], ["salary", "Salary"], ["points_per_1k", "Points per $1K"],
    ["own", "Ownership"], ["ceiling", "Ceiling"], ["player", "Player"],
  ],
  showdown: [
    ["projection", "Projection"], ["salary", "Salary"], ["points_per_1k", "Points per $1K"], ["ceiling", "Ceiling"],
    ["total_own", "Ownership"], ["cpt_own", "Captain ownership"],
    ["cpt_salary", "Captain salary"], ["cpt_projection", "Captain projection"], ["player", "Player"],
  ],
};
