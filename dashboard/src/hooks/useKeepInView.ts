import { useLayoutEffect, type RefObject } from 'react';

const MARGIN = 8;

/** Shift an open popover sideways so it stays inside the window (phones: the toolbar wraps and a popover anchored to
 * its button could stick out on the left or right). Runs after every render while open. */
export function useKeepInView(ref: RefObject<HTMLElement | null>, open: boolean) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!open || !el) return;
    el.style.transform = '';
    const r = el.getBoundingClientRect();
    const maxRight = document.documentElement.clientWidth - MARGIN;
    let dx = 0;
    if (r.right > maxRight) dx = maxRight - r.right;
    if (r.left + dx < MARGIN) dx = MARGIN - r.left;
    if (dx) el.style.transform = `translateX(${Math.round(dx)}px)`;
  });
}
