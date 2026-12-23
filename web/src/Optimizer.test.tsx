import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Optimizer } from "./Optimizer";
import type { Player } from "./model";
import { slate } from "./slate";

afterEach(cleanup);

describe("optimizer pool controls", () => {
  it("keeps excluded players visible so they can be included again", async () => {
    const onPlayersChange = vi.fn();
    const onPoolChanged = vi.fn();
    render(<Optimizer initialPlayers={slate} onBack={vi.fn()} onPlayersChange={onPlayersChange} onPoolChanged={onPoolChanged} onSolved={vi.fn()} theme="light" onThemeChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Exclude Nikola Jokic" }));

    expect(await screen.findByRole("button", { name: "Include Nikola Jokic" })).toBeDefined();
    await waitFor(() => expect(onPoolChanged).toHaveBeenCalledOnce());
    fireEvent.click(screen.getByRole("button", { name: "Include Nikola Jokic" }));
    expect(await screen.findByRole("button", { name: "Exclude Nikola Jokic" })).toBeDefined();
    await waitFor(() => expect(onPlayersChange).toHaveBeenCalled());
  });

  it("discards a solve result if the player pool changes while solving", () => {
    class FakeWorker {
      static instances: FakeWorker[] = [];
      onmessage: ((event: MessageEvent) => void) | null = null;
      onerror: ((event: ErrorEvent) => void) | null = null;
      terminated = false;
      constructor() { FakeWorker.instances.push(this); }
      postMessage() {}
      terminate() { this.terminated = true; }
      addEventListener() {}
      removeEventListener() {}
      dispatchEvent() { return true; }
    }
    vi.stubGlobal("Worker", FakeWorker as unknown as typeof Worker);
    const onSolved = vi.fn();
    render(<Optimizer initialPlayers={slate} onBack={vi.fn()} onPlayersChange={vi.fn()} onPoolChanged={vi.fn()} onSolved={onSolved} theme="light" onThemeChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Optimize lineup" }));
    const worker = FakeWorker.instances.at(-1)!;
    fireEvent.click(screen.getByRole("button", { name: "Lock Nikola Jokic" }));
    act(() => worker.onmessage?.(new MessageEvent("message", { data: { requestId: "1", kind: "success", result: { picks: [], objective: 0, salary: 0 } } })));

    expect(worker.terminated).toBe(true);
    expect(onSolved).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});

describe("optimizer pool table", () => {
  const player = (id: string, name: string, team: string, positions: string[], salary: number, projection: number): Player =>
    ({ id, name, team, positions, salary, projection, minutes: 30, locked: false, excluded: false });
  const pool = [
    player("1", "Bob Carter", "BOS", ["PG"], 6000, 30),
    player("2", "alice Young", "LAL", ["C"], 9000, 50),
    player("3", "Carl Adams", "BOS", ["SF", "PF"], 4000, 20),
  ];
  const renderPool = () => render(<Optimizer initialPlayers={pool} onBack={vi.fn()} onPlayersChange={vi.fn()} onPoolChanged={vi.fn()} onSolved={vi.fn()} theme="light" onThemeChange={vi.fn()} />);
  const names = () => [...document.querySelectorAll(".player-name")].map((node) => node.textContent);

  it("sorts a text column case-insensitively, ascending then descending", () => {
    renderPool();
    const header = screen.getByRole("button", { name: /^Player/ });
    fireEvent.click(header);
    expect(names()).toEqual(["alice Young", "Bob Carter", "Carl Adams"]);
    fireEvent.click(header);
    expect(names()).toEqual(["Carl Adams", "Bob Carter", "alice Young"]);
  });

  it("sorts a numeric column descending first, then ascending", () => {
    renderPool();
    const header = screen.getByRole("button", { name: /^Salary/ });
    fireEvent.click(header);
    expect(names()).toEqual(["alice Young", "Bob Carter", "Carl Adams"]);
    fireEvent.click(header);
    expect(names()).toEqual(["Carl Adams", "Bob Carter", "alice Young"]);
  });

  it("cycles the FPTS column descending-start, ascending, unsorted, descending", () => {
    renderPool();
    const header = screen.getByRole("button", { name: /^FPTS/ });
    expect(names()).toEqual(["alice Young", "Bob Carter", "Carl Adams"]);
    fireEvent.click(header);
    expect(names()).toEqual(["Carl Adams", "Bob Carter", "alice Young"]);
    fireEvent.click(header);
    expect(names()).toEqual(["Bob Carter", "alice Young", "Carl Adams"]);
    fireEvent.click(header);
    expect(names()).toEqual(["alice Young", "Bob Carter", "Carl Adams"]);
  });

  it("filters by name, team and position text", () => {
    renderPool();
    const search = screen.getByLabelText("Search players");
    fireEvent.change(search, { target: { value: "bos" } });
    expect(names()).toEqual(["Bob Carter", "Carl Adams"]);
    fireEvent.change(search, { target: { value: "pf" } });
    expect(names()).toEqual(["Carl Adams"]);
    fireEvent.change(search, { target: { value: "ALICE" } });
    expect(names()).toEqual(["alice Young"]);
    fireEvent.change(search, { target: { value: "zzz" } });
    expect(screen.getByText("No players match")).toBeDefined();
  });
});

describe("optimizer minutes column", () => {
  const player = (id: string, name: string, minutes: number): Player =>
    ({ id, name, team: "BOS", positions: ["PG"], salary: 5000, projection: 30, minutes, locked: false, excluded: false });
  const renderPool = (pool: Player[]) => render(<Optimizer initialPlayers={pool} onBack={vi.fn()} onPlayersChange={vi.fn()} onPoolChanged={vi.fn()} onSolved={vi.fn()} theme="light" onThemeChange={vi.fn()} />);

  it("hides the MIN column when every player has 0 minutes", () => {
    renderPool([player("1", "Bob Carter", 0), player("2", "alice Young", 0)]);
    expect(screen.getByRole("button", { name: /^FPTS/ })).toBeDefined();
    expect(screen.queryByRole("button", { name: /^MIN/ })).toBeNull();
  });

  it("shows the MIN column when any player has minutes, even if a search leaves only zero-minute players", () => {
    renderPool([player("1", "Bob Carter", 0), player("2", "alice Young", 0), player("3", "Carl Adams", 28)]);
    expect(screen.getByRole("button", { name: /^MIN/ })).toBeDefined();
    fireEvent.change(screen.getByLabelText("Search players"), { target: { value: "alice" } });
    expect(document.querySelectorAll(".player-name").length).toBe(1);
    expect(screen.getByRole("button", { name: /^MIN/ })).toBeDefined();
  });
});

describe("optimizer ownership and value columns", () => {
  const player = (id: string, name: string, salary: number, projection: number, ownership?: number): Player =>
    ({ id, name, team: "BOS", positions: ["PG"], salary, projection, minutes: 30, ownership, locked: false, excluded: false });
  const renderPool = (pool: Player[]) => render(<Optimizer initialPlayers={pool} onBack={vi.fn()} onPlayersChange={vi.fn()} onPoolChanged={vi.fn()} onSolved={vi.fn()} theme="light" onThemeChange={vi.fn()} />);
  const names = () => [...document.querySelectorAll(".player-name")].map((node) => node.textContent);
  const pool = () => [player("1", "Ann A", 5000, 30, 12.34), player("2", "Bob B", 4000, 20, 0), player("3", "Cy C", 0, 25), player("4", "Di D", 8000, 44, 30)];

  it("shows ownership with one decimal and a percent sign, blank when absent", () => {
    renderPool(pool());
    const rows = [...document.querySelectorAll("tbody tr")];
    const cells = (name: string) => [...rows.find((row) => row.textContent?.includes(name))!.querySelectorAll("td")].map((cell) => cell.textContent);
    expect(cells("Ann A")).toContain("12.3%");
    expect(cells("Bob B")).toContain("0.0%");
    expect(cells("Cy C").some((text) => text?.includes("%"))).toBe(false);
  });

  it("hides OWN when no player has ownership, even if search leaves players without it", () => {
    renderPool([player("1", "Ann A", 5000, 30), player("2", "Bob B", 4000, 20)]);
    expect(screen.queryByRole("button", { name: /^OWN/ })).toBeNull();
    cleanup();
    renderPool(pool());
    fireEvent.change(screen.getByLabelText("Search players"), { target: { value: "Cy" } });
    expect(screen.getByRole("button", { name: /^OWN/ })).toBeDefined();
  });

  it("shows points per $1K with two decimals, blank at zero salary, following projection edits and reset", () => {
    renderPool(pool());
    const valueOf = (name: string) => [...document.querySelectorAll("tbody tr")].find((row) => row.textContent?.includes(name))!.querySelector("td:nth-child(4)")!.textContent;
    expect(valueOf("Ann A")).toBe("6.00");
    expect(valueOf("Cy C")).toBe("");
    fireEvent.change(screen.getByLabelText("Projection for Ann A"), { target: { value: "35" } });
    expect(valueOf("Ann A")).toBe("7.00");
    fireEvent.click(screen.getByRole("button", { name: /Reset projections/ }));
    expect(valueOf("Ann A")).toBe("6.00");
  });

  it.each(["OWN", "PTS/\\$1K"])("sorts %s both ways with blanks last", (label) => {
    renderPool(pool());
    const header = () => screen.getByRole("button", { name: new RegExp(`^${label}`) });
    fireEvent.click(header());
    const first = names();
    fireEvent.click(header());
    const second = names();
    expect(first[3]).toBe("Cy C"); // blank stays last whichever way
    expect(second[3]).toBe("Cy C");
    expect(first.slice(0, 3)).toEqual(second.slice(0, 3).reverse());
  });

  it("still sorts by projected points, highest first, by default", () => {
    renderPool(pool());
    expect(names()).toEqual(["Di D", "Ann A", "Cy C", "Bob B"]);
  });
});
