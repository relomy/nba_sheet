import { useEffect, useRef } from "react";
import type { Viewing } from "./LineupLayout";
import type { Tab } from "./OpenOn";
import type { LineupSession } from "./useLineupSession";

export type Place = { tab: Tab; viewing: Viewing };

/**
 * A solve shows Mine from the moment it starts. One that ends with no Mine to show, cancelled or failed, goes back to
 * where the user was, unless they have gone somewhere else since or the pool it was solving is gone.
 */
export function useSolveView({ mine, solving, failure, source }: Pick<LineupSession, "mine" | "solving" | "failure" | "source">, tab: Tab, restore: (before: Place) => void) {
  const before = useRef<(Place & Pick<LineupSession, "source">) | null>(null);
  useEffect(() => {
    if (solving) return;
    const place = before.current;
    before.current = null;
    if (place && !mine && place.source === source) restore({ tab: place.tab, viewing: place.viewing });
  }, [solving, failure]);
  // Leaving the lineup's tab while it solves is the user's own move.
  useEffect(() => { if (tab !== "lineup") before.current = null; }, [tab]);
  return {
    remember: (place: Place) => { before.current = { ...place, source }; },
    forget: () => { before.current = null; },
  };
}
