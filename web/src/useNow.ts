import { useEffect, useState } from "react";

/** The time, read again every 20 seconds while `active` and the tab is visible, and at once when the tab comes back. */
export function useNow(active = true): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    let timer: ReturnType<typeof setInterval> | undefined;
    const read = () => setNow(Date.now());
    const follow = () => {
      clearInterval(timer);
      if (document.visibilityState !== "visible") return;
      read();
      timer = setInterval(read, 20_000);
    };
    follow();
    document.addEventListener("visibilitychange", follow);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", follow); };
  }, [active]);
  return now;
}
