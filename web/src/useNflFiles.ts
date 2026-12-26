import { useCallback, useEffect, useRef, useState } from "react";
import type { NflFile, NflSource } from "./nfl";
import { fetchNfl, type PublishedNfl } from "./nfl-loader";
import type { NflFiles } from "./newer-data";

export const SOURCES: NflSource[] = ["main", "mini", "showdown"];

export type NflResults = Partial<Record<NflSource, PublishedNfl>>;

export const fileOf = (result: PublishedNfl | undefined): NflFile | null =>
  (result?.status === "loaded" || result?.status === "example" ? result.file : null);

/** The published files as they are now, over what an earlier check found; null when neither route answered with one. */
export async function latestNfl(previous: NflFiles | null): Promise<NflFiles | null> {
  const found = await Promise.all(SOURCES.map(async (name) => {
    const result = await fetchNfl(name);
    return result.status === "loaded" ? [[name, result.file] as const] : [];
  }));
  const files = found.flat();
  return files.length ? { ...previous, ...Object.fromEntries(files) } : null;
}

/** Loads the three NFL sources, each independently of the other. */
export function useNflFiles() {
  const [results, setResults] = useState<NflResults>({});
  const mounted = useRef(true);
  const load = useCallback((name: NflSource) => {
    setResults((current) => ({ ...current, [name]: undefined }));
    void fetchNfl(name).then((result) => { if (mounted.current) setResults((current) => ({ ...current, [name]: result })); });
  }, []);
  useEffect(() => {
    mounted.current = true;
    for (const name of SOURCES) load(name);
    return () => { mounted.current = false; };
  }, [load]);
  /** Puts newer files on screen. */
  const replace = (files: NflFiles) => setResults((current) => ({
    ...current, ...Object.fromEntries(Object.entries(files).map(([name, file]) => [name, { status: "loaded", file }])),
  }));
  return { results, load, replace };
}
