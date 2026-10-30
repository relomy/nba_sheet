import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Optimizer } from "./Optimizer";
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
