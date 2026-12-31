import { useEffect, useRef, useState } from "react";
import { NO_COPY } from "./lineup-export";
import type { ShareCard } from "./share-card";
import { hasShareSheet } from "./share-image";
import { ShareImageButton, useCardImage } from "./ShareButton";
import "./receipt.css";

const TAPS = 5;
const QUICK_MS = 500;
/** A tap is a press let go this soon, having moved no further than this. */
const PRESS_MS = 400;
const MOVED_PX = 10;

/** Handlers that call `onFive` on the fifth of five quick taps or clicks. A hold, a drag or a scroll starts the count again. */
export function useFiveTaps(onFive: () => void) {
  const taps = useRef({ count: 0, last: -Infinity, press: null as { x: number; y: number; at: number } | null });
  // Not a click handler: screen readers would announce the text as clickable.
  const ours = (event: React.PointerEvent) => event.button === 0 && event.isPrimary;
  return {
    onPointerDown: (event: React.PointerEvent) => {
      if (!ours(event)) return;
      const state = taps.current;
      // The last press was never let go here.
      if (state.press) state.count = 0;
      state.press = { x: event.clientX, y: event.clientY, at: event.timeStamp };
    },
    onPointerUp: (event: React.PointerEvent) => {
      if (!ours(event)) return;
      const state = taps.current;
      const { press } = state;
      state.press = null;
      if (!press || event.timeStamp - press.at > PRESS_MS || Math.hypot(event.clientX - press.x, event.clientY - press.y) > MOVED_PX) { state.count = 0; return; }
      state.count = event.timeStamp - state.last <= QUICK_MS ? state.count + 1 : 1;
      state.last = event.timeStamp;
      if (state.count < TAPS) return;
      state.count = 0;
      // Quick clicks also select the words under them.
      getSelection()?.removeAllRanges();
      onFive();
    },
  };
}

/** The lineup as a till receipt, over the page. */
export function Receipt({ card, onClose }: { card: ShareCard; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [said, setSaid] = useState(NO_COPY);
  const [sheet] = useState(hasShareSheet);
  const made = useCardImage("receipt", card, true);
  const { file, failed } = made;
  const [url, setUrl] = useState("");
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    if (!file) return;
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  // The role is spelt out for the page's shortcuts, which look for it.
  return <dialog ref={dialog} role="dialog" className="receipt" aria-label="Receipt" onClose={onClose}
    onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}>
    <div className="receipt-body">
      <div className="receipt-paper">{url
        ? <img src={url} alt={`Receipt: ${card.rows.map(({ name }) => name).join(", ")}. ${card.salary} used, ${card.total} projected points.`} />
        : <p role="status">{failed ? "The receipt couldn't be printed." : "Printing…"}</p>}</div>
      <p className="receipt-said" role="status">{said.message}</p>
      <div className="receipt-actions">
        <button type="button" onClick={() => dialog.current?.close()}>Close</button>
        <ShareImageButton made={made} sheet={sheet} onSaid={setSaid} />
      </div>
    </div>
  </dialog>;
}
