import { useCallback, useRef } from "react";

/** A little longer than the slide in dock.css. */
const SLIDE_MS = 450;

/**
 * Slides the bottom card away when its last row goes. The card empties at once, as React has it; what slides is a
 * copy of how it looked, which keyboard and screen readers never reach. With reduced motion there is no copy.
 */
export function useLeaving() {
  const stop = useRef(() => {});
  return useCallback((card: HTMLDivElement | null) => {
    stop.current();
    if (!card) return;
    let ghost: HTMLElement | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let shown: Node[] = [];
    const drop = () => { clearTimeout(timer); ghost?.remove(); ghost = null; };
    const look = () => {
      const rows = card.querySelector(".dock-row");
      if (rows) {
        drop();
        shown = [...card.querySelectorAll(".dock-run,.dock-row,.dock-error")].map((node) => node.cloneNode(true));
      } else if (shown.length) {
        if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === false) {
          ghost = document.createElement("div");
          ghost.className = "dock dock-leaving";
          ghost.setAttribute("inert", "");
          ghost.setAttribute("aria-hidden", "true");
          ghost.append(...shown);
          card.after(ghost);
          timer = setTimeout(drop, SLIDE_MS);
        }
        shown = [];
      }
    };
    const watch = new MutationObserver(look);
    watch.observe(card, { childList: true, subtree: true, characterData: true, attributes: true });
    look();
    stop.current = () => { watch.disconnect(); drop(); };
  }, []);
}
