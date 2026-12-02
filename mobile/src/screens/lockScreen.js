// quick-fixes item 13 (owner, 2 Dec): the "DhaShu is locked" screen, redesigned. Only the UI changes: the
// lock rule (item 14: Immediately / 1 min / 5 min, expectExternal), appLock.verify(), appLock.unlocked(),
// FLAG_SECURE / the privacy cover and "nothing biometric is stored" stay exactly as they are in appLock.js
// and main.js. This screen can be seen by anyone holding the phone: it shows the member's FIRST NAME only,
// never a photo, phone number or anything else.
//
// The unlock attempt is a small state machine kept OUTSIDE the DOM (one per lock episode), so a re-render
// while locked (resume guard, offline banner…) never opens a second system prompt and keeps its message.
import {icon} from '../icons.js';

export const MESSAGES = {
  failed: 'Not unlocked. Try again.',
  fallback: 'Use your phone PIN, or sign out and sign in again.',
  checking: 'Checking…',
};
export const FALLBACK_AFTER = 3;      // failed tries before the "use your phone PIN" line
const ENTER_MS = 320, SUCCESS_MS = 460;

// "Saravana Kumar" -> "Saravana". Letters only from the first word; nothing when there is no usable name.
export function firstName(displayName) {
  const first = String(displayName || '').trim().split(/\s+/)[0] || '';
  const clean = first.replace(/[^\p{L}\p{M}'’-]/gu, '').slice(0, 40);
  return clean.length >= 2 ? clean : '';
}

export function createLockFlow(episode) {
  const s = {episode, prompted: false, busy: false, done: false, failures: 0, kind: 'idle', message: ''};
  async function attempt(deps) {
    if (s.busy || s.done) return false;                     // no double prompt on a double tap
    s.busy = true; s.kind = 'busy'; s.message = MESSAGES.checking; deps.update?.(s);
    let ok = false;
    try { ok = !!(await deps.verify()); } catch { ok = false; }
    s.busy = false;
    if (ok) {
      s.done = true; s.kind = 'success'; s.message = 'Unlocked'; deps.update?.(s);
      try { deps.haptic?.(); } catch { /* no haptics on this device */ }
      await deps.wait?.(deps.reducedMotion?.() ? 0 : SUCCESS_MS);
      await deps.onUnlocked();
      return true;
    }
    s.failures += 1;
    let available = true;
    try { available = !!(await deps.isAvailable?.()); } catch { available = false; }
    s.kind = !available || s.failures >= FALLBACK_AFTER ? 'fallback' : 'failed';
    s.message = MESSAGES[s.kind];
    deps.update?.(s);
    return false;
  }
  return {
    state: s,
    attempt,
    // The system prompt opens by itself ONCE per lock episode, after the emblem has come in.
    async autoPrompt(deps) {
      if (s.prompted || s.done) return false;
      s.prompted = true;
      await deps.wait?.(deps.reducedMotion?.() ? 0 : ENTER_MS);
      return attempt(deps);
    },
  };
}

let current = null;
export function flowFor(episode) {
  if (!current || current.state.episode !== episode) current = createLockFlow(episode);
  return current;
}
export function resetForTests() { current = null; }

const EMBLEM = `<svg class="lock-emblem-svg" viewBox="0 0 64 64" aria-hidden="true" focusable="false">
  <path class="lock-shackle" d="M22 29v-7a10 10 0 0 1 20 0v7"/>
  <rect class="lock-body" x="15" y="28" width="34" height="25" rx="6"/>
  <circle class="lock-keyhole" cx="32" cy="39" r="3"/><path class="lock-keyhole" d="M32 41.5v5"/>
</svg>`;

export function render({name, safe, episode}) {
  const s = flowFor(episode).state;
  const who = firstName(name);
  return `<main class="lock-screen" data-lock-state="${safe(s.kind)}" aria-labelledby="lock-title">
  <div class="lock-glow" aria-hidden="true"></div>
  <svg class="lock-thread" viewBox="0 0 400 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
    <path class="lock-thread-a" d="M-40 640 C 90 540, 150 420, 205 330 S 330 150, 450 90"/>
    <path class="lock-thread-b" d="M-40 170 C 80 250, 140 360, 200 420 S 330 600, 450 700"/>
  </svg>
  <div class="lock-inner">
    <p class="lock-wordmark">DhaShu</p>
    <div class="lock-emblem" aria-hidden="true"><span class="lock-ring"></span><span class="lock-check-ring"></span>${EMBLEM}</div>
    <h1 class="lock-title" id="lock-title" tabindex="-1">${who ? `Welcome back, ${safe(who)}` : 'Welcome back'}</h1>
    <p class="lock-text">Unlock with your fingerprint, face or phone PIN</p>
    <p class="lock-status${s.kind === 'failed' || s.kind === 'fallback' ? ' is-note' : ''}" id="lock-status" role="status" aria-live="polite">${safe(s.kind === 'idle' ? '' : s.message)}</p>
    <button type="button" id="app-unlock" class="primary lock-unlock" aria-describedby="lock-status" ${s.busy || s.done ? 'disabled aria-busy="true"' : ''}>
      ${s.busy ? '<span class="lock-spinner" aria-hidden="true"></span>' : icon('fingerprint', {size: 22})}<span class="lock-unlock-label">${s.busy ? 'Checking…' : 'Unlock'}</span></button>
    <button type="button" id="lock-signout" class="text-button lock-signout">Sign out</button>
  </div>
</main>`;
}

// Patch the screen in place for a state change (no full re-render, so focus and the animation stay put).
export function paint(root, s) {
  const main = root.querySelector?.('.lock-screen');
  if (!main) return;
  main.dataset.lockState = s.kind;
  const status = root.querySelector('#lock-status');
  if (status) { status.textContent = s.kind === 'idle' ? '' : s.message; status.classList.toggle('is-note', s.kind === 'failed' || s.kind === 'fallback'); }
  const button = root.querySelector('#app-unlock');
  if (button) {
    button.disabled = s.busy || s.done;
    if (s.busy || s.done) button.setAttribute('aria-busy', 'true'); else button.removeAttribute('aria-busy');
    const label = button.querySelector('.lock-unlock-label');
    if (label) label.textContent = s.busy ? 'Checking…' : 'Unlock';
    const spin = button.querySelector('.lock-spinner'), svg = button.querySelector('svg');
    if (s.busy && !spin) { const sp = (globalThis.document?.createElement?.('span')); if (sp) { sp.className = 'lock-spinner'; sp.setAttribute('aria-hidden', 'true'); (svg || label)?.before?.(sp); } if (svg) svg.style.display = 'none'; }
    if (!s.busy && spin) { spin.remove?.(); if (svg) svg.style.display = ''; }
  }
  if (s.kind === 'failed' || s.kind === 'fallback') {
    const emblem = root.querySelector('.lock-emblem');
    emblem?.classList.remove('is-shake'); void emblem?.offsetWidth; emblem?.classList.add('is-shake');
  }
}

// ctx: {episode, verify, isAvailable, onUnlocked, signOut, haptic, reducedMotion, wait}
export function bind(root, ctx) {
  const flow = flowFor(ctx.episode);
  const deps = {...ctx, update: (s) => paint(root, s), wait: ctx.wait || ((ms) => new Promise((r) => setTimeout(r, ms)))};
  root.querySelector('#app-unlock')?.addEventListener('click', () => { flow.attempt(deps); });
  root.querySelector('#lock-signout')?.addEventListener('click', () => { ctx.signOut?.(); });
  // The title is announced on show (focus moves to the heading, without scrolling).
  root.querySelector('#lock-title')?.focus?.({preventScroll: true});
  flow.autoPrompt(deps);
  return flow;
}
