import type { NflSource } from "./nfl";

/** Each source's ownership fields, with the wide table's heading and its short form. */
export const OWNERS: Record<NflSource, [key: string, label: string, short: string][]> = {
  main: [["small_own", "Small own", "Own"], ["large_own", "Large own", "Large own"]],
  mini: [["own", "Own", "Own"]],
  showdown: [["total_own", "Total own", "Own"], ["cpt_own", "Captain own", "CPT own"]],
};

export const OWNERSHIP_KEYS = new Set(["total_own", "cpt_own"]);

/** "above" is not a field of ETR's: it is the price chart's difference, and only the phone's list offers it. */
export const SORT_OPTIONS: Record<NflSource, [key: string, label: string][]> = {
  main: [
    ["projection", "Projection"], ["salary", "Salary"], ["points_per_1k", "Pts/$1K"],
    ["small_own", "Ownership, small field"], ["large_own", "Ownership, large field"], ["above", "Above price"],
    ["floor", "Floor"], ["ceiling", "Ceiling"], ["player", "Player"],
  ],
  mini: [
    ["projection", "Projection"], ["salary", "Salary"], ["points_per_1k", "Pts/$1K"],
    ["own", "Ownership"], ["above", "Above price"], ["ceiling", "Ceiling"], ["player", "Player"],
  ],
  showdown: [
    ["projection", "Projection"], ["salary", "Salary"], ["points_per_1k", "Pts/$1K"], ["ceiling", "Ceiling"],
    ["total_own", "Ownership"], ["cpt_own", "Captain ownership"], ["above", "Above price"],
    ["cpt_salary", "Captain salary"], ["cpt_projection", "Captain projection"], ["player", "Player"],
  ],
};
