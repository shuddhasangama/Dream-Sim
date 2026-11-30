// ui-ux 13: the last good copy of each screen's data, IN MEMORY for this session only
// (never written to device storage). When a load fails because of the network, the
// screen shows that copy read-only under an "Offline" banner with a Retry button.
import {isTransient} from '../session.js';

export const BANNER = 'Offline – showing your last saved view';

export function isOfflineError(e) {
  return isTransient(e) || e?.status === 0 || /network|offline|timed? ?out|failed to fetch/i.test(String(e?.message || ''));
}

export function createLastGood() {
  const store = new Map();
  return {
    remember(key, data) { if (!key) return; if (data) store.set(key, data); else store.delete(key); },
    get(key) { return store.get(key) || null; },
    has(key) { return store.has(key); },
    clear() { store.clear(); },     // sign-out: nothing from this member survives
    get size() { return store.size; },
  };
}

export function renderBanner(safe = (v) => v) {
  return `<div class="offline-banner" role="status"><span>${safe(BANNER)}</span><button type="button" id="offline-retry" class="secondary">Retry</button></div>`;
}

// Read-only: every control in the screen body is disabled, except Retry, Back and the tab bar.
export function makeReadOnly(main) {
  main?.querySelectorAll('button, input, select, textarea').forEach((el) => {
    if (el.closest('.offline-banner, .toolbar, .p-tabbar')) return;
    el.disabled = true;
    el.setAttribute('aria-disabled', 'true');
  });
}
