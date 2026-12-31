import { useEffect, useRef, useState } from "react";
import { cardImage, type LookName } from "./card-image";
import type { CopyResult } from "./lineup-export";
import type { ShareCard } from "./share-card";
import { hasShareSheet, shareImage } from "./share-image";

/** Edits come in bursts, so a card is only drawn ahead once it has stopped changing. */
const SETTLED_MS = 250;

/**
 * The image of a card. With `ahead` it is made as soon as the card settles, so a tap finds it finished; otherwise when
 * it is asked for. `failed` says that making it ahead didn't work.
 */
export function useCardImage(look: LookName, card: ShareCard, ahead: boolean) {
  const key = JSON.stringify(card);
  const [made, setMade] = useState<{ key: string; file: File | null } | null>(null);
  useEffect(() => {
    if (!ahead) return;
    let current = true;
    const timer = setTimeout(() => {
      cardImage(look, card).catch((error: unknown) => { console.error(error); return null; })
        .then((file) => { if (current) setMade({ key, file }); });
    }, SETTLED_MS);
    return () => { current = false; clearTimeout(timer); };
  }, [look, key, ahead]);
  const latest = made?.key === key ? made : null;
  return {
    file: latest?.file ?? null,
    failed: latest !== null && !latest.file,
    image: () => (latest?.file ? Promise.resolve(latest.file) : cardImage(look, card)),
  };
}

/** Shares an image and confirms it on the button. `onSaid` gets what happened, in words. */
export function ShareImageButton({ image, onSaid }: { image: () => Promise<File>; onSaid: (said: CopyResult) => void }) {
  const [done, setDone] = useState<"Shared" | "Copied">();
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const busy = useRef(false);
  useEffect(() => () => clearTimeout(timer.current), []);
  const share = async () => {
    if (busy.current) return;
    busy.current = true;
    const { done, ...said } = await shareImage(image());
    busy.current = false;
    onSaid(said);
    setDone(done);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setDone(undefined), 1300);
  };
  // Every word is laid out, so the button never changes width.
  return <button type="button" className="meta-copy" onClick={() => void share()}>
    {(["Share", "Shared", "Copied"] as const).map((word) =>
      <span key={word} style={{ visibility: word === (done ?? "Share") ? undefined : "hidden" }}>{word}</span>)}
  </button>;
}

/** The lineup panel's Share button. */
export function ShareButton({ card, onSaid }: { card: ShareCard; onSaid: (said: CopyResult) => void }) {
  const [sheet] = useState(hasShareSheet);
  const { image } = useCardImage("lineup", card, sheet);
  return <ShareImageButton image={image} onSaid={onSaid} />;
}
