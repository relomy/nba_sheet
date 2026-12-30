/**
 * Milliseconds since this call, for throttles. `performance.now()` can stand still while a device sleeps and the wall
 * clock can be stepped either way, so the larger of the two is taken: at worst something runs early.
 */
export function stopwatch(): () => number {
  const mono = performance.now();
  const wall = Date.now();
  return () => Math.max(performance.now() - mono, Math.abs(Date.now() - wall));
}
