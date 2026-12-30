import { useEffect, useState } from "react";

/** The time, read again every 20 seconds while `active`, and at once when the tab comes back. */
export function useNow(active = true): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    const read = () => setNow(Date.now());
    read();
    const timer = setInterval(read, 20_000);
    document.addEventListener("visibilitychange", read);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", read); };
  }, [active]);
  return now;
}
