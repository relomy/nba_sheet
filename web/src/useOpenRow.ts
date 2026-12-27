import { useLayoutEffect, useRef, useState } from "react";
import type { Tab } from "./OpenOn";
import type { RowEditor } from "./PlayerPanel";

/** Which of the two lists of rows; each is also the tab that shows it on a narrow screen. */
export type List = Tab;

/**
 * The one open player panel. A wide screen shows both lists, so it remembers which one the panel is in, and a window
 * that narrows shows that list's tab.
 */
export function useOpenRow(wide: boolean, showTab: (tab: Tab) => void) {
  const [open, setRow] = useState<{ id: string; list: List } | null>(null);
  const wasWide = useRef(wide);
  useLayoutEffect(() => {
    if (wasWide.current === wide) return;
    wasWide.current = wide;
    if (!wide && open) showTab(open.list);
  }, [wide]);
  return {
    open,
    /** Opens a player's panel, or closes whichever is open. */
    setOpen: (id: string | null, list: List = "lineup") => setRow(id === null ? null : { id, list }),
    editorOf: (list: List, actions: RowEditor["actions"]): RowEditor => ({
      open: open?.list === list ? open.id : null,
      onOpen: (id) => setRow(id === null ? null : { id, list }),
      actions,
    }),
  };
}
