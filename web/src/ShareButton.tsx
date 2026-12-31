import { useEffect, useRef, useState } from "react";
import { cardImage, type LookName } from "./card-image";
import type { CopyResult } from "./lineup-export";
import type { ShareCard } from "./share-card";
import { copyImage, hasShareSheet, NO_IMAGE, openShareSheet, type ShareResult } from "./share-image";

/** Edits come in bursts, so a card is only drawn ahead once it has stopped changing. */
const SETTLED_MS = 250;

/** A card's image: `file` once it is made ahead, or `failed` when that didn't work and `retry` is worth a try. */
export type CardImage = { file: File | null; failed: boolean; retry: () => void; image: () => Promise<File> };

/** The image of a card. With `ahead` it is made as soon as the card settles; `image` gives it, making it if need be. */
export function useCardImage(look: LookName, card: ShareCard, ahead: boolean): CardImage {
  const key = JSON.stringify(card);
  const [made, setMade] = useState<{ key: string; file: File | null } | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!ahead) return;
    // An older card's image can finish after a newer one's.
    let current = true;
    const timer = setTimeout(() => {
      cardImage(look, card).catch((error: unknown) => { console.error(error); return null; })
        .then((file) => { if (current) setMade({ key, file }); });
    }, SETTLED_MS);
    return () => { current = false; clearTimeout(timer); };
  }, [look, key, ahead, attempt]);
  const latest = made?.key === key ? made : null;
  return {
    file: latest?.file ?? null,
    failed: latest !== null && !latest.file,
    retry: () => { setMade(null); setAttempt((count) => count + 1); },
    image: () => (latest?.file ? Promise.resolve(latest.file) : cardImage(look, card)),
  };
}

/**
 * Shares an image and confirms it on the button. `onSaid` gets what happened, in words. A share sheet needs the image
 * finished before the tap, so until then the button is dimmed, and a tap only makes it say to wait.
 */
export function ShareImageButton({ made, sheet, onSaid }: { made: CardImage; sheet: boolean; onSaid: (said: CopyResult) => void }) {
  const { file, failed } = made;
  const preparing = sheet && !file && !failed;
  const [done, setDone] = useState<"Shared" | "Copied">();
  const [waiting, setWaiting] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const busy = useRef(false);
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => { if (!preparing) setWaiting(false); }, [preparing]);
  const share = async () => {
    if (preparing) { setWaiting(true); return; }
    if (sheet && !file) { onSaid(NO_IMAGE); made.retry(); return; }
    if (busy.current) return;
    busy.current = true;
    let result: ShareResult;
    try {
      // Nothing may come between the tap and the sheet.
      result = await (sheet && file ? openShareSheet(file) : copyImage(made.image()));
    } catch (error) {
      // Even the download can fail.
      console.error(error);
      result = NO_IMAGE;
    } finally {
      busy.current = false;
    }
    const { done, ...said } = result;
    onSaid(said);
    setDone(done);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setDone(undefined), 1300);
  };
  const shown = preparing && waiting ? "Wait…" : done ?? "Share";
  // Every word is laid out, so the button never changes width. Not `disabled`, which would drop the focus.
  return <button type="button" className="meta-copy" aria-disabled={preparing || undefined}
    aria-label={preparing ? "Share, preparing the image" : undefined} onClick={() => void share()}>
    {(["Share", "Shared", "Copied", "Wait…"] as const).map((word) =>
      <span key={word} style={{ visibility: word === shown ? undefined : "hidden" }}>{word}</span>)}
  </button>;
}

/** The lineup panel's Share button. */
export function ShareButton({ card, onSaid }: { card: ShareCard; onSaid: (said: CopyResult) => void }) {
  const [sheet] = useState(hasShareSheet);
  return <ShareImageButton made={useCardImage("lineup", card, sheet)} sheet={sheet} onSaid={onSaid} />;
}
