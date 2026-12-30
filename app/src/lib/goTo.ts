/**
 * Goes to an entry, and stays there while the browser settles. Back and Forward make
 * it restore a position of its own a moment later, measured on the list as it was.
 * A reader who scrolls, taps, presses a key or moves the focus ends that.
 */
export function goTo(target: Pick<HTMLElement, "focus" | "scrollIntoView">) {
  const place = () => target.scrollIntoView({ behavior: "instant" });
  target.focus({ preventScroll: true });
  place();
  const focused = document.activeElement;
  const hold = new AbortController();
  const { signal } = hold;
  const end = () => hold.abort();
  // A page that isn't in front gets no event when an assistive tool moves the focus,
  // so this looks where the focus is.
  const settle = () => (document.activeElement === focused ? place() : end());
  window.addEventListener("scroll", settle, { signal });
  for (const act of ["wheel", "touchstart", "pointerdown", "keydown", "popstate"]) {
    window.addEventListener(act, end, { signal, passive: true });
  }
  window.setTimeout(end, 400);
}
