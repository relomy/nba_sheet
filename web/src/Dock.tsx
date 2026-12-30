import { useCallback, useRef, useState } from "react";
import { useLeaving } from "./useLeaving";
import { TriangleAlert, X } from "lucide-react";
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

/** The one card pinned at the bottom of the screen; its rows stack in it. Only the sport on screen may have one. */
export function Dock({ children }: { children: React.ReactNode }) {
  const height = useDockHeight();
  const leaving = useLeaving();
  const ref = useCallback((node: HTMLDivElement | null) => { height(node); leaving(node); }, [height, leaving]);
  return <div className="dock" ref={ref}>{children}</div>;
}

type NoticeProps = {
  /** Whether there is newer data to offer. */
  offered: boolean;
  title: string;
  /** A quieter second line. */
  detail?: string;
  /** How often newer data has been loaded, from here or elsewhere. */
  loads: number;
  /** Announced once the newer data is on screen. */
  loadedText: string;
  dismissLabel: string;
  onLoad: () => void;
  onDismiss: () => void;
};

/** Offers newer data. It stays mounted while there is nothing to offer, so screen readers hear it arrive. */
export function NewerNotice({ offered, title, detail, loads, loadedText, dismissLabel, onLoad, onDismiss }: NoticeProps) {
  const [seen, setSeen] = useState(loads);
  if (offered && seen !== loads) setSeen(loads);
  const loaded = loads !== seen;
  return <>
    <p className="sr-only" role="status">{offered ? [`${title} available`, detail].filter(Boolean).join(". ") : loaded ? loadedText : ""}</p>
    {offered && <div className="dock-row dock-newer" role="group" aria-label="Newer data">
      <b className="dock-text">{title}{detail && <small>{detail}</small>}</b>
      <button type="button" className="dock-soft" onClick={onLoad}>Load</button>
      <button type="button" className="dock-dismiss" aria-label={dismissLabel} onClick={onDismiss}><X size={18} strokeWidth={2.4} aria-hidden="true" /></button>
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
  return <>
    {solving && <div className="dock-run" role="progressbar" aria-label="Optimizing" />}
    <div className="dock-row" role="group" aria-label="Changes">
      <b className="dock-text">{solving ? "Optimizing…" : changeBar?.text ?? "Not optimized"}</b>
      {(changeBar || mine || solving) && <button type="button" className="dock-reset" onClick={onReset}>Reset</button>}
      {solving
        ? <button type="button" className="dock-soft" onClick={cancel}>Cancel</button>
        : (changeBar?.canOptimize ?? true) && <button type="button" className="dock-go" onClick={onOptimize} aria-keyshortcuts="Meta+Enter Control+Enter">Optimize</button>}
    </div>
    {failure && <p className="dock-error" role="alert"><TriangleAlert size={17} strokeWidth={2.3} aria-hidden="true" />{failure}</p>}
  </>;
}
