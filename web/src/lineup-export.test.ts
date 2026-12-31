import { afterEach, expect, it, vi } from "vitest";
import { download } from "./lineup-export";

afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

it("keeps the file's address until well after the click", () => {
  vi.useFakeTimers();
  URL.createObjectURL = () => "blob:x";
  const revoke = URL.revokeObjectURL = vi.fn();
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

  download(new Blob(["x"]), "x.png");
  vi.advanceTimersByTime(10_000);
  expect(click).toHaveBeenCalledTimes(1);
  expect(revoke).not.toHaveBeenCalled();

  vi.advanceTimersByTime(60_000);
  expect(revoke).toHaveBeenCalledWith("blob:x");
});
