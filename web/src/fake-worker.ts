import { act } from "@testing-library/react";

/** Stands in for the solver worker, replying only when the test says so. */
export class FakeWorker {
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: ErrorEvent) => void) | null = null;
  terminated = false;
  posted: unknown[] = [];
  postMessage(message: unknown) { this.posted.push(message); }
  terminate() { this.terminated = true; }
  reply(data: unknown) { act(() => this.onmessage?.(new MessageEvent("message", { data }))); }
  fail(message: string) { act(() => this.onerror?.({ message } as ErrorEvent)); }
}
