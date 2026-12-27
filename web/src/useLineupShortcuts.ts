import { useEffect } from "react";

/** "/" searches players; Ctrl or Cmd + Enter optimizes, or cancels a running solve. Only one view may be enabled. */
export function useLineupShortcuts({ enabled, onSearch, onSolve }: { enabled: boolean; onSearch: () => void; onSolve: () => void }) {
  useEffect(() => {
    if (!enabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      // An open sheet has the keyboard to itself.
      if ((event.target as HTMLElement).closest?.('[role="dialog"]')) return;
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes((event.target as HTMLElement).tagName);
      if (event.key === "/" && !event.metaKey && !event.ctrlKey && !event.altKey && !typing) {
        event.preventDefault();
        onSearch();
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        onSolve();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });
}
