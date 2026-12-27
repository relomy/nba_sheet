import { useEffect, useMemo, useRef, useState } from "react";
import { PriceChart, type PriceChartProps } from "./PriceChart";
import type { Tab } from "./OpenOn";
import type { List } from "./useOpenRow";
import { chartPlayers, priceChart } from "./price-chart";
import { ROWS } from "./LineupTable";
import type { Player } from "./model";

type Options = Pick<PriceChartProps, "players" | "lineup" | "solving"> & {
  /** The same players as published. */
  source: ReadonlyMap<string, Player>;
  byPosition: boolean;
  /** Whether a player's panel can open at all. */
  editable?: boolean;
  /** The page holding the rows. */
  rootRef: React.RefObject<HTMLElement | null>;
  wide: boolean;
  tab: Tab;
  onTab: (tab: Tab) => void;
  onOpen: (id: string, list: List) => void;
  onClearFilters: () => void;
};

const NONE: ReadonlyMap<string, number> = new Map();

/** Where a row opened from the chart comes to rest, in pixels below the top of the screen; lower beside the lineup. */
const ROW_AT = 160;
const WIDE_ROW_AT = 300;

/**
 * The page's price chart, given who the search and filters leave, and the way from it to a player's panel.
 * `leftOut` says whether the chart has players it doesn't draw, and
 * `above` by how many points each player beats what their salary usually buys.
 */
export function usePriceChart({ rootRef, wide, tab, onTab, onOpen, onClearFilters, source, byPosition, editable = true, ...chart }: Options) {
  const lineupKey = [...chart.lineup].join();
  const drawing = useMemo(() => priceChart(chartPlayers(chart.players, source), chart.lineup, byPosition), [chart.players, source, lineupKey, byPosition]);
  const memory: PriceChartProps["memory"] = useRef(new Map());
  const [target, setTarget] = useState<{ id: string; list: List; cleared: boolean } | null>(null);
  useEffect(() => {
    if (!target) return;
    const row = [...rootRef.current?.querySelectorAll<HTMLElement>(ROWS[target.list]) ?? []].find((each) => each.dataset.player === target.id);
    if (!row && !target.cleared) {
      // The search or a filter is hiding the row.
      onClearFilters();
      setTarget({ ...target, cleared: true });
      return;
    }
    setTarget(null);
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const behavior = still ? "auto" : "smooth";
    // Beside the players the lineup column scrolls on its own, so only the panel under the row has to come into view.
    if (row && wide && target.list === "lineup") row.nextElementSibling?.scrollIntoView?.({ block: "nearest", behavior });
    else if (row) document.documentElement.scrollBy?.({ top: row.getBoundingClientRect().top - (wide ? WIDE_ROW_AT : ROW_AT), behavior });
  }, [target]);

  const edit = (id: string) => {
    const list: List = chart.lineup.has(id) && (wide || tab === "lineup") ? "lineup" : "players";
    if (!wide && tab === "lineup" && list === "players") onTab("players");
    onOpen(id, list);
    setTarget({ id, list, cleared: false });
  };
  return {
    chart: (shown?: ReadonlySet<string>) => <PriceChart {...chart} size={wide ? "large" : "small"} chart={drawing} memory={memory} shown={shown} onEdit={editable ? edit : undefined} />,
    leftOut: drawing?.leftOut ?? false,
    above: drawing?.above ?? NONE,
  };
}
