/** The parts of a mouse event that say what the click is for. */
export interface Click {
  button: number;
  altKey: boolean;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
}

/** A click the page may handle itself. With a modifier or another button, the browser opens the
 * link in a new tab or window, or saves it. */
export function isPlainClick(e: Click): boolean {
  return e.button === 0 && !(e.altKey || e.ctrlKey || e.metaKey || e.shiftKey);
}
