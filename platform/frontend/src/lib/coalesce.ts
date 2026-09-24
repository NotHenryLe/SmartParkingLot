/**
 * Coalescing for bursts of live events - spec 2026-09-19 section 5.2 (2a
 * follow-up M6). `flush` runs once, `delayMs` after the first trigger of a
 * burst; triggers inside that window are absorbed.
 */

export interface Coalescer {
  /** Ask for a flush: open the window, or join the one already open. */
  trigger(): void;
  /** Drop a pending flush, as on unmount. The coalescer stays usable. */
  cancel(): void;
}

export function coalesce(flush: () => void, delayMs: number): Coalescer {
  let timer: ReturnType<typeof setTimeout> | null = null;
  return {
    trigger() {
      if (timer !== null) return;
      timer = setTimeout(() => {
        timer = null;
        flush();
      }, delayMs);
    },
    cancel() {
      if (timer !== null) clearTimeout(timer);
      timer = null;
    },
  };
}
