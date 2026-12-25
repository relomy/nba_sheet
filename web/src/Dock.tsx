import { useCallback, useRef, useState } from "react";
import { X } from "lucide-react";
import type { LineupSession } from "./useLineupSession";
import "./dock.css";

/** Publishes the dock's height, so the page can leave room for it. */
function useDockHeight() {
  const observer = useRef<ResizeObserver | null>(null);
  return useCallback((node: HTMLDivElement | null) => {
    observer.current?.disconnect();
    const root = document.documentElement;
    if (!node || typeof ResizeObserver === "undefined") { root.style.removeProperty("--dock-h"); return; }
    observer.current = new ResizeObserver(() => root.style.setProperty("--dock-h", `${node.offsetHeight}px`));
    observer.current.observe(node);
  }, []);
}

/** Bars pinned at the bottom of the screen, stacked. Only the sport on screen may have one. */
export function Dock({ children }: { children: React.ReactNode }) {
  const ref = useDockHeight();
  return <div className="dock" ref={ref}>{children}</div>;
}

type NoticeProps = {
  /** Whether there is newer data to offer. */
  offered: boolean;
  title: string;
  /** A quieter second line. */
  detail?: string;
  /** Announced once the newer data is on screen. */
  loadedText: string;
  dismissLabel: string;
  onLoad: () => void;
  onDismiss: () => void;
};

/** Offers newer data. It stays mounted while there is nothing to offer, so screen readers hear it arrive. */
export function NewerNotice({ offered, title, detail, loadedText, dismissLabel, onLoad, onDismiss }: NoticeProps) {
  const [loaded, setLoaded] = useState(false);
  if (offered && loaded) setLoaded(false);
  return <>
    <p className="sr-only" role="status">{offered ? [title, detail].filter(Boolean).join(". ") : loaded ? loadedText : ""}</p>
    {offered && <div className="dock-bar" role="group" aria-label="Newer data">
      <div className="dock-row">
        <div className="dock-text">
          <span>{title}</span>
          {detail && <small>{detail}</small>}
        </div>
        <button type="button" className="dock-load" onClick={() => { setLoaded(true); onLoad(); }}>Load</button>
        <button type="button" className="dock-dismiss" aria-label={dismissLabel} onClick={onDismiss}><X size={18} aria-hidden="true" /></button>
      </div>
    </div>}
  </>;
}

/** What has changed since the last solve, and the way to solve again. Absent while there is nothing to say. */
export function ChangeRow({ session: { changeBar, solving, failure, mine, cancel }, onReset, onOptimize }: {
  session: Pick<LineupSession, "changeBar" | "solving" | "failure" | "mine" | "cancel">;
  onReset: () => void;
  onOptimize: () => void;
}) {
  if (!changeBar && !solving && !failure) return null;
  return <div className="dock-bar">
    <div className="dock-row" role="group" aria-label="Changes">
      <span className="nba-count">{solving ? "Optimizing…" : changeBar?.text ?? "Not optimized"}</span>
      {(changeBar || mine) && <button type="button" className="nba-link" onClick={onReset}>Reset</button>}
      {solving
        ? <button type="button" className="nba-primary" onClick={cancel}>Cancel</button>
        : (changeBar?.canOptimize ?? true) && <button type="button" className="nba-primary" onClick={onOptimize} aria-keyshortcuts="Meta+Enter Control+Enter">Optimize</button>}
    </div>
    {failure && <p className="nba-fail" role="alert">{failure}</p>}
  </div>;
}
