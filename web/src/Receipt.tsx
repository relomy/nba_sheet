import { useEffect, useRef, useState } from "react";
import { NO_COPY } from "./lineup-export";
import type { ShareCard } from "./share-card";
import { ShareImageButton, useCardImage } from "./ShareButton";
import "./receipt.css";

const TAPS = 5;
const QUICK_MS = 500;

/** Calls `onFive` on the fifth of five quick taps or clicks. */
export function useFiveTaps(onFive: () => void) {
  const taps = useRef({ count: 0, last: -Infinity });
  // Not a click handler: screen readers would announce the text as clickable. A scroll or long drag never gets here.
  return (event: React.PointerEvent) => {
    if (event.button !== 0 || !event.isPrimary) return;
    const { count, last } = taps.current;
    const next = event.timeStamp - last <= QUICK_MS ? count + 1 : 1;
    taps.current = { count: next === TAPS ? 0 : next, last: event.timeStamp };
    if (next !== TAPS) return;
    // Quick clicks also select the words under them.
    getSelection()?.removeAllRanges();
    onFive();
  };
}

/** The lineup as a till receipt, over the page. */
export function Receipt({ card, onClose }: { card: ShareCard; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [said, setSaid] = useState(NO_COPY);
  const { file, failed, image } = useCardImage("receipt", card, true);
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
        <ShareImageButton image={image} onSaid={setSaid} />
      </div>
    </div>
  </dialog>;
}
