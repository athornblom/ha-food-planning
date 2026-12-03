/* Pull a full-screen view down to close it, as with sheets in most apps. */

// Pulled this far, or flicked down this fast, it closes; otherwise it snaps back.
const CLOSE_AT = 120;
const FLICK = 0.6; // px per ms
// Moves smaller than this are taps, and decide nothing yet.
const SLOP = 8;
const ANIMATION = 200;

/**
 * Lets `panel` be pulled down while `scroller` (what scrolls it) is at the
 * top. Only one finger, and only while `enabled()`.
 */
export function pullToClose(scroller, panel, onClose, enabled = () => true) {
  let start = null;
  let last = null;
  let pulling = false;

  const move = (offset, animate) => {
    panel.style.transition = animate ? `transform ${ANIMATION}ms ease-out` : "none";
    panel.style.transform = offset ? `translateY(${offset}px)` : "";
    // The dark background fades as the view goes.
    scroller.style.backgroundColor = `rgba(0, 0, 0, ${0.55 * Math.max(0, 1 - offset / 400)})`;
  };

  scroller.addEventListener(
    "touchstart",
    (ev) => {
      start = null;
      pulling = false;
      if (ev.touches.length !== 1 || !enabled() || scroller.scrollTop > 0) return;
      start = last = { y: ev.touches[0].clientY, at: ev.timeStamp };
    },
    { passive: true }
  );

  scroller.addEventListener(
    "touchmove",
    (ev) => {
      if (!start) return;
      if (ev.touches.length !== 1) {
        start = null;
        if (pulling) move(0, true);
        return;
      }
      const y = ev.touches[0].clientY;
      const offset = y - start.y;
      if (!pulling) {
        if (offset < -SLOP) start = null; // scrolling the recipe
        if (offset > SLOP && scroller.scrollTop <= 0) pulling = true;
        if (!pulling) return;
      }
      // Not scroll, and not the browser's pull-to-refresh.
      ev.preventDefault();
      move(Math.max(0, offset), false);
      last = { y, at: ev.timeStamp, speed: (y - last.y) / Math.max(1, ev.timeStamp - last.at) };
    },
    { passive: false }
  );

  const end = () => {
    if (!start || !pulling) {
      start = null;
      return;
    }
    const offset = last.y - start.y;
    start = null;
    pulling = false;
    if (offset > CLOSE_AT || (last.speed > FLICK && offset > SLOP * 3)) {
      move(window.innerHeight || 800, true);
      setTimeout(onClose, ANIMATION);
    } else {
      move(0, true);
    }
  };
  scroller.addEventListener("touchend", end, { passive: true });
  scroller.addEventListener("touchcancel", end, { passive: true });
}
