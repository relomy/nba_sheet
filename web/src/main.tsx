import React, { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { NbaView } from "./NbaView";
import { NflView } from "./NflView";
import { AppHeader, Segmented } from "./AppHeader";
import type { Player } from "./model";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";
import { restorePersonalState, savePersonalState } from "./personal-state";
import { fetchSnapshot, type PublishedSnapshot } from "./snapshot-loader";
import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import "./style.css";

const SPORTS = [{ value: "nba", label: "NBA" }, { value: "nfl", label: "NFL" }] as const;

function App({ firstRequest }: { firstRequest: Promise<PublishedSnapshot> }) {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      const saved = localStorage.getItem("baseline-theme");
      return saved === "light" || saved === "dark" ? saved : matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    } catch { return "light"; }
  });
  const [request, setRequest] = useState(firstRequest);
  /** How the last request ended; null while it is pending. */
  const [published, setPublished] = useState<PublishedSnapshot | null>(null);
  const [snapshot, setSnapshot] = useState<SlateSnapshot | null>(null);
  const [players, setPlayers] = useState<Player[]>([]);
  const [view, setView] = useState<"nba" | "nfl">("nba");
  const [nflOpened, setNflOpened] = useState(false);
  const [error, setError] = useState("");
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [imported, setImported] = useState("");
  /** Puts a snapshot on screen, whether the user imported it or the request delivered it. */
  const showSnapshot = useCallback((next: SlateSnapshot) => {
    setSnapshot(next);
    setPlayers(restorePersonalState(next, localStorage));
    setError("");
  }, []);

  // Nothing can be imported or edited until a request ends, so its snapshot replaces no one's work.
  useEffect(() => {
    let ignore = false;
    void request.then((result) => {
      if (ignore) return;
      setPublished(result);
      if (result.status === "loaded" || result.status === "example") showSnapshot(result.snapshot);
    });
    return () => { ignore = true; };
  }, [request, showSnapshot]);

  const retry = () => {
    setPublished(null);
    setError("");
    setRequest(fetchSnapshot());
  };

  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem("baseline-theme", theme); } catch { /* Theme still applies for this session. */ } }, [theme]);
  useEffect(() => {
    if (!snapshot) return;
    try { savePersonalState(snapshot, players, localStorage); } catch { /* Browser privacy settings may disable local storage. */ }
  }, [snapshot, players]);

  const loadSnapshot = (value: unknown) => {
    try {
      const next = parseSnapshot(value);
      showSnapshot(next);
      return next;
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not read this snapshot.");
    }
  };

  const importFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    // Cleared first, so importing the same slate again is announced again.
    setImported("");
    try {
      const next = loadSnapshot(JSON.parse(await file.text()));
      if (!next) return;
      // Import is at the bottom of the page; the new slate starts at the top.
      document.documentElement.scrollTop = 0;
      setImported(`Imported ${next.slate.name}.`);
    } catch { setError("This file is not valid snapshot JSON."); }
  };

  const clearSnapshot = () => {
    setSnapshot(null);
    setPlayers([]);
    setError("");
    setImported("");
  };

  return <main className={`app-shell sport-${view}`}>
    <AppHeader theme={theme} onThemeChange={() => setTheme((value) => value === "dark" ? "light" : "dark")}>
      <Segmented label="Sport" options={SPORTS} value={view} onChange={(name) => { setView(name); if (name === "nfl") setNflOpened(true); }} />
    </AppHeader>
    <div className="page-wrap" id="top">
      {nflOpened && <div hidden={view !== "nfl"}><NflView /></div>}
      <div hidden={view !== "nba"}>
        <NbaView snapshot={snapshot} published={published} onRetry={retry} players={players} active={view === "nba"} error={error} onDismissError={() => setError("")}
          onPlayersChange={setPlayers} onImport={() => fileRef.current?.click()}
          onClear={clearSnapshot} onShowExample={() => loadSnapshot(syntheticExample)} />
        <input ref={fileRef} type="file" accept="application/json,.json" hidden onChange={importFile} />
      </div>
    </div>
    <p className="sr-only" role="status">{imported}</p>
  </main>;
}

const root = createRoot(document.getElementById("root")!);
root.render(<React.StrictMode><App firstRequest={fetchSnapshot()} /></React.StrictMode>);
if (import.meta.hot) import.meta.hot.dispose(() => root.unmount());
