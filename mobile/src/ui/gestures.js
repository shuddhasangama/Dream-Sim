// ui-ux 5 + 14: edge swipe-back on inner screens and pull-to-refresh on Home, Reach
// and Week. Touch only; the visual feedback is a transform set from JS (CSSOM is
// allowed by the strict CSP, inline style attributes are not).
export const EDGE_PX = 24;          // a swipe must start this close to the left edge
export const SWIPE_PX = 80;         // and travel this far right
export const PULL_PX = 58;          // damped pull distance that triggers a refresh
export const PULL_MAX = 110;

export function isSwipeBack(start, end) {
  if (!start || !end) return false;
  const dx = end.x - start.x, dy = Math.abs(end.y - start.y);
  return start.x <= EDGE_PX && dx >= SWIPE_PX && dy < dx * 0.6;
}

export function pullDistance(start, now, scrollTop) {
  if (!start || scrollTop > 0) return 0;
  const dy = now.y - start.y;
  if (dy <= 0 || Math.abs(now.x - start.x) > dy) return 0;
  return Math.min(PULL_MAX, dy * 0.55);
}
export const shouldRefresh = (distance) => distance >= PULL_PX;

const point = (e) => ({x: e.touches?.[0]?.clientX ?? e.changedTouches?.[0]?.clientX ?? 0, y: e.touches?.[0]?.clientY ?? e.changedTouches?.[0]?.clientY ?? 0});

// Wired once on the document; the callbacks say whether a gesture applies right now.
export function wireGestures(doc, {canSwipeBack, onSwipeBack, canPull, onPull, indicator}) {
  let start = null, pulling = 0, mode = null;
  const scroller = () => doc.scrollingElement || doc.documentElement;
  doc.addEventListener('touchstart', (e) => {
    if (e.touches.length !== 1 || doc.body.classList.contains('has-sheet')) { start = null; return; }
    start = point(e); pulling = 0;
    mode = start.x <= EDGE_PX && canSwipeBack() ? 'swipe' : canPull() && scroller().scrollTop <= 0 ? 'pull' : null;
  }, {passive: true});
  doc.addEventListener('touchmove', (e) => {
    if (!start || mode !== 'pull') return;
    pulling = pullDistance(start, point(e), scroller().scrollTop);
    indicator?.(pulling, false);
  }, {passive: true});
  doc.addEventListener('touchend', (e) => {
    if (!start) return;
    const end = point(e);
    if (mode === 'swipe' && isSwipeBack(start, end)) onSwipeBack();
    if (mode === 'pull') { const go = shouldRefresh(pulling); indicator?.(0, go); if (go) onPull(); }
    start = null; mode = null; pulling = 0;
  }, {passive: true});
}

export function renderPullIndicator() {
  return '<div class="pull-indicator" aria-hidden="true"><span class="spinner"></span></div>';
}
