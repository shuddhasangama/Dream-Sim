// quick-fixes item 16 (owner, 2 Dec phone test): REACH's range filters as ONE custom dual-thumb control.
// Layout root cause of the old box: two native <input type="range"> stacked on a LINEAR 0-1,600 km track, so a
// normal 0-40 km range filled 2.5 % of the width — both thumbs overlapped at the left, only one could be grabbed,
// the selected bar was invisible, and the native (green) thumb ignored our theme. Here distance uses a stepped
// scale (0 · 10 · 25 · 50 · 100 · 200 · 500 · 1,000 · 1,600 km evenly spaced), values snap to the slider's own
// step (10 km), the thumbs can never cross, and every number reads the Indian way.
// Pure functions first (unit-tested without a DOM), then a small binder for the sheet.

export const DISTANCE_STOPS = [0, 10, 25, 50, 100, 200, 500, 1000, 1600];
export const QUICK_PICKS = [10, 25, 50, 100];
const UNIT_WORDS = {km: 'kilometres', yrs: 'years', cm: 'centimetres', kg: 'kilograms', in: 'inches'};

export function fmt(n) { return Number(n).toLocaleString('en-IN'); }

export function scaleFor(s) {
  if (s.key === 'distance_km') {
    const stops = DISTANCE_STOPS.filter((v) => v >= s.min && v <= s.max);
    return {kind: 'stops', stops};
  }
  return {kind: 'linear', min: s.min, max: s.max};
}

export function toPct(value, scale) {
  if (scale.kind === 'linear') {
    const span = scale.max - scale.min;
    return span > 0 ? Math.min(100, Math.max(0, ((value - scale.min) / span) * 100)) : 0;
  }
  const st = scale.stops, n = st.length - 1;
  if (value <= st[0]) return 0;
  if (value >= st[n]) return 100;
  const i = st.findIndex((v, k) => value >= v && value <= st[k + 1]);
  return ((i + (value - st[i]) / (st[i + 1] - st[i])) / n) * 100;
}

// The quick stops (10 · 25 · 50 · 100 … km) are always exact; everything else snaps to the step (10 km), half up
// (the server rounds the same way, so the app and the saved value always agree).
export function snap(value, s) {
  const clamped = Math.min(s.max, Math.max(s.min, value));
  if (s.key === 'distance_km' && DISTANCE_STOPS.includes(clamped)) return clamped;
  const v = s.min + Math.floor((value - s.min) / s.step + 0.5) * s.step;
  return Math.min(s.max, Math.max(s.min, v));
}

export function fromPct(pct, scale, s) {
  const p = Math.min(100, Math.max(0, pct));
  let raw;
  if (scale.kind === 'linear') raw = scale.min + (p / 100) * (scale.max - scale.min);
  else {
    const st = scale.stops, n = st.length - 1, pos = (p / 100) * n, i = Math.min(n - 1, Math.floor(pos));
    raw = st[i] + (pos - i) * (st[i + 1] - st[i]);
  }
  return snap(raw, s);
}

// Move one thumb; the other never gets crossed (they may meet).
export function moveThumb(lo, hi, which, value, s) {
  const v = snap(value, s);
  return which === 'lo' ? [Math.min(v, hi), hi] : [lo, Math.max(v, lo)];
}

export function readout(s, lo, hi) {
  if (s.key === 'distance_km') return lo <= s.min ? `Up to ${fmt(hi)} km` : `${fmt(lo)}–${fmt(hi)} km`;
  return `${fmt(lo)}–${fmt(hi)} ${s.unit}`;
}
export function chipValue(s, lo, hi) {
  if (s.ignored) return 'Any';
  if (s.key === 'distance_km') return lo <= s.min ? `up to ${fmt(hi)} km` : `${fmt(lo)}–${fmt(hi)} km`;
  return `${lo}–${hi} ${s.unit}`;
}
export function valueText(s, v) { return `${fmt(v)} ${UNIT_WORDS[s.unit] || s.unit}`; }

export function quickRange(s, km) { return [s.min, Math.min(s.max, km)]; }
export function nextStop(hi) { return DISTANCE_STOPS.find((v) => v > hi) ?? null; }

export function impactLine(now, nowHi, next, nextHi) {
  if (now == null) return '';
  let text = `${fmt(now)} ${now === 1 ? 'person fits' : 'people fit'} at ${fmt(nowHi)} km`;
  if (next != null && nextHi != null && next > now) text += ` · +${fmt(next - now)} at ${fmt(nextHi)} km`;
  return text;
}

// One call after the member stops moving for `ms` (no request per pixel). timers is injectable for tests.
export function debounce(fn, ms, timers = {set: (f, t) => setTimeout(f, t), clear: (id) => clearTimeout(id)}) {
  let id = null;
  const call = (...args) => { if (id != null) timers.clear(id); id = timers.set(() => { id = null; fn(...args); }, ms); };
  call.cancel = () => { if (id != null) timers.clear(id); id = null; };
  return call;
}

// A small cache for previews (key -> counts), so moving back and forth never repeats a request.
export function previewCache(fetcher, limit = 40) {
  const map = new Map();
  return async (lever, lo, hi) => {
    const key = `${lever}:${lo}:${hi}`;
    if (map.has(key)) return map.get(key);
    const value = await fetcher(lever, lo, hi);
    map.set(key, value);
    if (map.size > limit) map.delete(map.keys().next().value);
    return value;
  };
}

// ── DOM binder ─────────────────────────────────────────────────────────────────────────────────
// root: the .range-slider element. onChange(lo, hi) on every move (local draw only); onSettle(lo, hi) when a drag
// ends or a key is pressed. Positions are set as properties (CSP-safe: no inline style attributes in markup).
export function bindRangeSlider(root, s, {lo, hi, onChange, onSettle}) {
  const scale = scaleFor(s);
  const track = root.querySelector('.rs-track');
  const fill = root.querySelector('.rs-fill');
  const thumbs = {lo: root.querySelector('[data-thumb="lo"]'), hi: root.querySelector('[data-thumb="hi"]')};
  let state = {lo, hi};
  const draw = () => {
    const a = toPct(state.lo, scale), b = toPct(state.hi, scale);
    fill.style.left = a + '%'; fill.style.width = Math.max(0, b - a) + '%';
    for (const which of ['lo', 'hi']) {
      const t = thumbs[which]; if (!t) continue;
      t.style.left = (which === 'lo' ? a : b) + '%';
      t.setAttribute('aria-valuenow', String(state[which]));
      t.setAttribute('aria-valuetext', valueText(s, state[which]));
    }
  };
  const set = (which, value, settle) => {
    const [l, h] = moveThumb(state.lo, state.hi, which, value, s);
    if (l === state.lo && h === state.hi) { if (settle) onSettle?.(state.lo, state.hi); return; }
    state = {lo: l, hi: h}; draw(); onChange?.(l, h);
    if (settle) onSettle?.(l, h);
  };
  const pctAt = (clientX) => { const r = track.getBoundingClientRect(); return r.width ? ((clientX - r.left) / r.width) * 100 : 0; };
  let dragging = null;
  const nearest = (value) => (!thumbs.lo || Math.abs(value - state.hi) <= Math.abs(value - state.lo) ? 'hi' : 'lo');
  root.addEventListener('pointerdown', (e) => {
    if (root.classList.contains('is-disabled')) return;
    const value = fromPct(pctAt(e.clientX), scale, s);
    dragging = e.target.closest?.('[data-thumb]')?.dataset.thumb || nearest(value);
    root.setPointerCapture?.(e.pointerId); thumbs[dragging]?.focus?.({preventScroll: true});
    root.classList.add('is-dragging');
    set(dragging, value, false);
    e.preventDefault();
  });
  root.addEventListener('pointermove', (e) => { if (dragging) set(dragging, fromPct(pctAt(e.clientX), scale, s), false); });
  const end = () => { if (!dragging) return; dragging = null; root.classList.remove('is-dragging'); onSettle?.(state.lo, state.hi); };
  root.addEventListener('pointerup', end); root.addEventListener('pointercancel', end);
  for (const which of ['lo', 'hi']) {
    thumbs[which]?.addEventListener('keydown', (e) => {
      if (root.classList.contains('is-disabled')) return;
      const big = s.key === 'distance_km' ? 50 : s.step * 5;
      const delta = {ArrowRight: s.step, ArrowUp: s.step, ArrowLeft: -s.step, ArrowDown: -s.step, PageUp: big, PageDown: -big}[e.key];
      if (e.key === 'Home') { set(which, s.min, true); e.preventDefault(); return; }
      if (e.key === 'End') { set(which, s.max, true); e.preventDefault(); return; }
      if (delta == null) return;
      e.preventDefault(); set(which, state[which] + delta, true);
    });
  }
  draw();
  return {get: () => ({...state}), set: (l, h) => { state = {lo: snap(l, s), hi: snap(Math.max(l, h), s)}; draw(); }};
}
