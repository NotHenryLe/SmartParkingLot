/**
 * Which review-queue session is "current" - plan 4d final review I2.
 *
 * The queue refetches while an operator works: a hold moves a session to the top, a release
 * moves it back. The current session is therefore tracked by id, never by position. When the
 * list changes the current one stays put; when it left (just confirmed, or released
 * elsewhere) the operator lands on the session that followed it in the previous list, so a
 * confirm advances exactly once. Pure, so tests/review-selection.test.ts runs it under Node.
 */

/** The id to show after the list changed from `previous` to `next`; null when `next` is empty. */
export function selectCurrent(
  previous: readonly number[],
  next: readonly number[],
  currentId: number | null,
): number | null {
  if (next.length === 0) return null;
  if (currentId !== null && next.includes(currentId)) return currentId;
  const at = currentId === null ? -1 : previous.indexOf(currentId);
  if (at < 0) return next[0];
  // The next session that was after it before, then the nearest one before it.
  for (let i = at + 1; i < previous.length; i++) if (next.includes(previous[i])) return previous[i];
  for (let i = at - 1; i >= 0; i--) if (next.includes(previous[i])) return previous[i];
  return next[0];
}

/** The parts of a keydown target that decide whether the queue's Enter and ArrowDown apply. */
export interface KeyTarget {
  tagName: string;
  id: string;
  isContentEditable: boolean;
}

/**
 * Whether the queue's shortcuts apply to a key pressed on `target` (plan 4e decision 6, final
 * review): on the plate input and on the page itself, yes; on anything else that has focus (a
 * release note, a button, a sidebar link) the key is that element's own.
 */
export function shortcutApplies(target: KeyTarget | null, plateInputId: string): boolean {
  if (target === null) return true;
  if (target.id === plateInputId) return true;
  return target.tagName.toUpperCase() === "BODY";
}

/**
 * Whether focus may go back to the plate field after an action finishes (final review): only if
 * it is still where the action started, or nowhere in particular (the page itself). A slow
 * Confirm must not pull focus out of a release note the operator has moved on to.
 */
export function mayRefocus<T extends KeyTarget>(atStart: T | null, now: T | null): boolean {
  return now === null || now === atStart || now.tagName.toUpperCase() === "BODY";
}

/** What a key does to the queue. A held-down Enter confirms once, not every session after it. */
export function queueKey(event: { key: string; repeat: boolean }): "confirm" | "next" | null {
  if (event.key === "Enter") return event.repeat ? null : "confirm";
  return event.key === "ArrowDown" ? "next" : null;
}

/**
 * Whether Confirm may save the session on screen. A held vehicle leaves through its release
 * (spec 6.6). While an answer is on its way, also one from the held panel, the browser has moved
 * the focus from its disabled button to the page, where Enter is the queue's: it must not clear
 * the flags of a vehicle that is just being marked wrong. `answers` counts those running, each
 * until its lists have been read again.
 */
export function mayConfirm(
  session: { held?: boolean } | undefined,
  { saving, answers }: { saving: boolean; answers: number },
): boolean {
  return session !== undefined && !session.held && !saving && answers === 0;
}

/**
 * What Confirm says once the queue has been read again (plan 5a). A plate that is also on
 * another session keeps this one in the queue until the vehicle is checked. `queued` is the
 * ids of the new queue, null when it could not be read.
 */
export function confirmNote(id: number, queued: readonly number[] | null): string {
  if (queued === null) return `Session ${id} saved.`;
  return queued.includes(id)
    ? `Session ${id} saved. It stays here until the vehicle is checked.`
    : `Session ${id} resolved.`;
}

/** The id after `currentId` in `ids`, staying on the last one. */
export function nextId(ids: readonly number[], currentId: number | null): number | null {
  if (ids.length === 0) return null;
  const at = currentId === null ? -1 : ids.indexOf(currentId);
  return ids[Math.min(at + 1, ids.length - 1)];
}
