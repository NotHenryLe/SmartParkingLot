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

const CONTROLS = new Set(["INPUT", "TEXTAREA", "SELECT", "BUTTON"]);

/**
 * Whether the queue's shortcuts apply to a key pressed on `target` (plan 4e decision 6): on the
 * plate input and outside any control, yes; on another field (a release note) or a button, the
 * key is that control's own.
 */
export function shortcutApplies(target: KeyTarget | null, plateInputId: string): boolean {
  if (target === null) return true;
  if (target.id === plateInputId) return true;
  return !CONTROLS.has(target.tagName.toUpperCase()) && !target.isContentEditable;
}

/** The id after `currentId` in `ids`, staying on the last one. */
export function nextId(ids: readonly number[], currentId: number | null): number | null {
  if (ids.length === 0) return null;
  const at = currentId === null ? -1 : ids.indexOf(currentId);
  return ids[Math.min(at + 1, ids.length - 1)];
}
