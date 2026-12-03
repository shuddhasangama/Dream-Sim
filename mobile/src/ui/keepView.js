// bgv-results "Scroll jump" (owner, 2 Dec): a background refresh re-renders the whole screen
// (root.innerHTML). Sections the screen did not track (e.g. "View document details") came back
// closed, the page got shorter and the browser pulled the member up by 240-260 px.
// snapshot() before such a render and restore() after it keep, in the same frame:
//  - every <details> open/closed exactly as the member left it,
//  - the element the member was reading at the same place on screen (a scroll anchor), so a
//    status chip that grows or shrinks above it never moves the page,
//  - otherwise the same scrollY.
// Used ONLY for background refreshes of the same screen; a member's own action may move focus.

const ANCHORS = '[data-keep],[data-step-card],[data-step],section[id],details,h1,h2,h3,.card';

export function keyOf(el, index) {
  if (el.id) return '#' + el.id;
  const data = el.dataset || {};
  if (data.keep) return 'keep:' + data.keep;
  if (data.stepCard) return 'card:' + data.stepCard;
  if (data.step) return 'step:' + data.step;
  if (el.tagName === 'DETAILS') {
    const summary = el.querySelector?.('summary');
    const text = (summary?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
    if (text) return 'details:' + text;
  }
  return (el.tagName || 'node') + ':' + index;
}

function keyed(root, selector) {
  const seen = new Map();
  return [...root.querySelectorAll(selector)].map((el) => {
    let key = keyOf(el, 0);
    if (key.endsWith(':0') && !el.id) {              // positional fallback: Nth of its tag
      const n = (seen.get(el.tagName) || 0); seen.set(el.tagName, n + 1); key = keyOf(el, n);
    }
    return [key, el];
  });
}

// The anchor's place without its own CSS transform: an entrance animation (translateY) in progress is
// not the element moving, so it must never scroll the page (dec3 scroll-jump root cause).
export function layoutTop(el, win = globalThis) {
  const box = el.getBoundingClientRect?.();
  if (!box) return null;
  const t = win.getComputedStyle?.(el)?.transform;
  const m = t && t !== 'none' ? /matrix(?:3d)?\(([^)]+)\)/.exec(t) : null;
  if (!m) return box.top;
  const v = m[1].split(',').map(Number);
  return box.top - (v.length === 16 ? v[13] : v[5]);
}

export function snapshot(root, win = globalThis) {
  if (!root?.querySelectorAll) return null;
  const open = new Map(keyed(root, 'details').map(([key, el]) => [key, !!el.open]));
  let anchor = null;
  for (const [key, el] of keyed(root, ANCHORS)) {
    const box = el.getBoundingClientRect?.();
    if (box && box.bottom > 0 && box.height > 0) { anchor = {key, top: layoutTop(el, win)}; break; }
  }
  return {y: win.scrollY || 0, open, anchor};
}

export function restore(root, snap, win = globalThis) {
  if (!snap || !root?.querySelectorAll) return false;
  for (const [key, el] of keyed(root, 'details')) {
    if (snap.open.has(key) && el.open !== snap.open.get(key)) el.open = snap.open.get(key);
  }
  if (snap.anchor) {
    const match = keyed(root, ANCHORS).find(([key]) => key === snap.anchor.key);
    const top = match ? layoutTop(match[1], win) : null;
    if (top !== null && top !== undefined) {
      const delta = top - snap.anchor.top;
      if (Math.abs(delta) >= 1) win.scrollTo?.(0, (win.scrollY || 0) + delta);
      return true;
    }
  }
  if (Math.abs((win.scrollY || 0) - snap.y) >= 1) win.scrollTo?.(0, snap.y);
  return true;
}
