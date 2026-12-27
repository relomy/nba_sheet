import { useSyncExternalStore } from "react";

export type Sort<Key extends string = string> = { key: Key; direction: "asc" | "desc" };

const WIDE = "(min-width: 1100px)";
const wideQuery = () => (typeof window.matchMedia === "function" ? window.matchMedia(WIDE) : null);
function watchWide(changed: () => void): () => void {
  const query = wideQuery();
  query?.addEventListener("change", changed);
  return () => query?.removeEventListener("change", changed);
}
const isWide = () => wideQuery()?.matches ?? false;
/** Whether the lineup and players sit side by side. Narrower pages, phones and tablets alike, give each a tab. */
export const useWide = () => useSyncExternalStore(watchWide, isWide);

/** Names sort A to Z first; numbers highest first. */
export const firstDirection = (key: string): Sort["direction"] => (["player", "name", "team", "position", "opponent"].includes(key) ? "asc" : "desc");

/** "J. Surname", or nothing for a one-word name. */
export function shortName(name: string): { initial: string; rest: string } | null {
  const parts = /^(\S)\S*\s+(.+)$/.exec(name);
  return parts ? { initial: parts[1], rest: parts[2] } : null;
}

/** One line per name. Narrow layouts swap in "J. Surname"; assistive technology always gets the full name. */
export function PlayerName({ name, shorten = true }: { name: string; shorten?: boolean }) {
  const short = shorten ? shortName(name) : null;
  if (!short) return <span className="sheet-name" title={name}>{name}</span>;
  return <span className="sheet-name" title={name}>
    <span className="sheet-name-full">{name}</span>
    <span className="sheet-name-short" aria-hidden="true"><b>{short.initial}. </b>{short.rest}</span>
  </span>;
}

/** A column heading that sorts. A second key names the value stacked beneath the first. */
export function SortHeader<Key extends string>({ keys, label, labels, short, sub, sort, onSort, className }: {
  keys: Key[]; label: string; labels: Record<Key, string>; short?: string; sub?: string; sort: Sort<Key>; onSort: (keys: Key[]) => void; className?: string;
}) {
  const active = keys.includes(sort.key);
  const onTop = sort.key === keys[0];
  const arrow = <span aria-hidden="true">{sort.direction === "asc" ? " ↑" : " ↓"}</span>;
  return <th role="columnheader" scope="col" className={className} aria-sort={active ? (sort.direction === "asc" ? "ascending" : "descending") : "none"}>
    <button type="button" aria-label={label} aria-description={active && !onTop ? `Sorted by ${labels[sort.key]}` : undefined} onClick={() => onSort(keys)}>
      <span className={onTop ? "sheet-sorted" : undefined}>{short ?? label}{onTop && arrow}</span>
      {sub && <small className={active && !onTop ? "sheet-sorted" : undefined}>{sub}{active && !onTop && arrow}</small>}
    </button>
  </th>;
}
