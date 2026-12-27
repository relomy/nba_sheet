import { useEffect, useRef, useState } from "react";
import { PriceChart, type PriceChartProps } from "./PriceChart";
import type { Tab } from "./OpenOn";

type Options = Pick<PriceChartProps, "players" | "source" | "lineup" | "byPosition" | "solving"> & {
  /** The page holding the rows. */
  rootRef: React.RefObject<HTMLElement | null>;
  tab: Tab;
  onTab: (tab: Tab) => void;
  onOpen: (id: string) => void;
  onClearFilters: () => void;
};

/** Where a row opened from the chart comes to rest, in pixels below the top of the screen. */
const ROW_AT = 160;

/** The page's price chart, given who the search and filters leave, and the way from it to a player's panel. */
export function usePriceChart({ rootRef, tab, onTab, onOpen, onClearFilters, ...chart }: Options) {
  const memory: PriceChartProps["memory"] = useRef(new Map());
  const [target, setTarget] = useState<{ id: string; cleared: boolean } | null>(null);
  useEffect(() => {
    if (!target) return;
    const row = [...rootRef.current?.querySelectorAll<HTMLElement>("[data-player]") ?? []].find((each) => each.dataset.player === target.id);
    if (!row && !target.cleared) {
      // The search or a filter is hiding the row.
      onClearFilters();
      setTarget({ id: target.id, cleared: true });
      return;
    }
    setTarget(null);
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (row) document.documentElement.scrollBy?.({ top: row.getBoundingClientRect().top - ROW_AT, behavior: still ? "auto" : "smooth" });
  }, [target]);

  const edit = (id: string) => {
    if (tab === "lineup" && !chart.lineup.has(id)) onTab("players");
    onOpen(id);
    setTarget({ id, cleared: false });
  };
  return (shown?: ReadonlySet<string>) => <PriceChart {...chart} memory={memory} shown={shown} onEdit={edit} />;
}
