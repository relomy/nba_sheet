import { useEffect, useRef } from "react";
import type { Viewing } from "./LineupLayout";
import type { Tab } from "./OpenOn";
import type { LineupSession } from "./useLineupSession";

export type Place = { tab: Tab; viewing: Viewing };

/**
 * A solve shows Mine from the moment it starts. One that is cancelled or fails with no Mine to show goes back to
 * where the user was, unless they have gone somewhere else since.
 */
export function useSolveView({ mine, failure, cancel }: Pick<LineupSession, "mine" | "failure" | "cancel">, tab: Tab, restore: (before: Place) => void) {
  const before = useRef<Place | null>(null);
  const goBack = () => {
    const place = before.current;
    before.current = null;
    if (place && !mine) restore(place);
  };
  useEffect(() => { if (failure) goBack(); }, [failure]);
  // Leaving the lineup's tab while it solves is the user's own move.
  useEffect(() => { if (tab !== "lineup") before.current = null; }, [tab]);
  return {
    remember: (place: Place) => { before.current = place; },
    forget: () => { before.current = null; },
    cancel: () => { cancel(); goBack(); },
  };
}
