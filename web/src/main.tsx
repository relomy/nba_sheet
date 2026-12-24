import React, { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { NbaView } from "./NbaView";
import { NflView } from "./NflView";
import { AppHeader, Segmented } from "./AppHeader";
import type { Player } from "./model";
import { parseSnapshot, type SlateSnapshot } from "./snapshot";
import { restorePersonalState, savePersonalState } from "./personal-state";
import { fetchSnapshot, syntheticSlate, type PublishedSnapshot } from "./snapshot-loader";
import syntheticExample from "../fixtures/synthetic-example-snapshot.json";
import "./style.css";

/** What the user has done with the example, so a late response can't undo it. */
type UserActivity = "none" | "working" | "replaced";

const SPORTS = [{ value: "nba", label: "NBA" }, { value: "nfl", label: "NFL" }] as const;

function App({ publishedSnapshot }: { publishedSnapshot: Promise<PublishedSnapshot> }) {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      const saved = localStorage.getItem("baseline-theme");
      return saved === "light" || saved === "dark" ? saved : matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    } catch { return "light"; }
  });
  const [snapshot, setSnapshot] = useState<SlateSnapshot | null>(syntheticSlate);
  const [players, setPlayers] = useState<Player[]>(() => restorePersonalState(syntheticSlate, localStorage));
  const [view, setView] = useState<"nba" | "nfl">("nba");
  const [nflOpened, setNflOpened] = useState(false);
  const [error, setError] = useState("");
  const fileRef = React.useRef<HTMLInputElement>(null);
  const userActivity = React.useRef<UserActivity>("none");
  const [newerAvailable, setNewerAvailable] = useState(false);
  const [imported, setImported] = useState("");
  const recordActivity = useCallback((activity: Exclude<UserActivity, "none">) => {
    // Replacing the example is final: working with it afterwards doesn't make it the example again.
    if (userActivity.current !== "replaced") userActivity.current = activity;
    if (activity === "replaced") setNewerAvailable(false);
  }, []);
  /** Puts a snapshot on screen, whether the user imported it or the late fetch delivered it. */
  const showSnapshot = useCallback((next: SlateSnapshot) => {
    setSnapshot(next);
    setPlayers(restorePersonalState(next, localStorage));
    setError("");
  }, []);

  useEffect(() => {
    let ignore = false;
    void publishedSnapshot.then((result) => {
      if (ignore) return;
      // The branches differ on purpose: a swap would discard the user's work, while a failure notice changes
      // nothing and stays true for as long as the example is what the user is working with.
      switch (result.status) {
        case "loaded":
          // Never swap under an active user: tell them instead, and a reload picks it up.
          if (userActivity.current === "none") showSnapshot(result.snapshot);
          else if (userActivity.current === "working") setNewerAvailable(true);
          break;
        case "failed":
          // Never displaces an error the user's own action raised.
          if (userActivity.current !== "replaced") setError((current) => current || result.notice);
          break;
        case "unpublished":
          break; // Nothing uploaded yet, so the example is the right thing to show.
      }
    });
    return () => { ignore = true; };
  }, [publishedSnapshot, showSnapshot]);

  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem("baseline-theme", theme); } catch { /* Theme still applies for this session. */ } }, [theme]);
  useEffect(() => {
    if (!snapshot) return;
    try { savePersonalState(snapshot, players, localStorage); } catch { /* Browser privacy settings may disable local storage. */ }
  }, [snapshot, players]);

  const loadSnapshot = (value: unknown) => {
    try {
      const next = parseSnapshot(value);
      recordActivity("replaced");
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
    recordActivity("replaced");
    setSnapshot(null);
    setPlayers([]);
    setError("");
    setImported("");
  };

  return <main className={`app-shell sport-${view}${newerAvailable ? " has-notice" : ""}`}>
    <AppHeader theme={theme} onThemeChange={() => setTheme((value) => value === "dark" ? "light" : "dark")}>
      <Segmented label="Sport" options={SPORTS} value={view} onChange={(name) => { setView(name); if (name === "nfl") setNflOpened(true); }} />
    </AppHeader>
    <div className="page-wrap" id="top">
      {nflOpened && <div hidden={view !== "nfl"}><NflView /></div>}
      <div hidden={view !== "nba"}>
        <NbaView snapshot={snapshot} players={players} active={view === "nba"} error={error} onDismissError={() => setError("")}
          onPlayersChange={setPlayers} onTouched={() => recordActivity("working")} onImport={() => fileRef.current?.click()}
          onClear={clearSnapshot} onShowExample={() => loadSnapshot(syntheticExample)} />
        <input ref={fileRef} type="file" accept="application/json,.json" hidden onChange={importFile} />
      </div>
    </div>
    <p className="sr-only" role="status">{imported}</p>
    {newerAvailable && <div className="update-notice" role="status">A newer snapshot is available, reload to load it.</div>}
  </main>;
}

const root = createRoot(document.getElementById("root")!);
root.render(<React.StrictMode><App publishedSnapshot={fetchSnapshot()} /></React.StrictMode>);
if (import.meta.hot) import.meta.hot.dispose(() => root.unmount());
