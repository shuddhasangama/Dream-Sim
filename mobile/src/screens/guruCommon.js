import {SUPPORT_EMAIL} from '../config.js';
// quick-fixes item 18 (owner, 2 Dec): "Need help?" must work at EVERY stage with no error. It is answered here on
// the phone (no server topic, so no 409 'stale_stage' and no network needed): the safety text, Report a problem,
// Contact support and the emergency line.
export function supportCard(safe) {
  return `<section class="card guru-support" id="guru-support" role="region" aria-labelledby="guru-support-title" tabindex="-1">
    <h2 id="guru-support-title">Need help?</h2>
    <p>You can decline a request or stop sharing at any time. In Week, expand Your comfort and safety to report or block a match. Reporting alone keeps your match active. Blocking ends it. Safety reports stay private.</p>
    <p class="guru-support-urgent"><strong>If you feel unsafe</strong>, leave and go somewhere public, contact someone you trust, and call <a href="tel:112">112</a> (India emergency) if you are in danger.</p>
    <div class="guru-support-actions"><button type="button" class="primary" data-support="report">Report a problem</button>
      <a class="secondary button-link" href="mailto:${safe(SUPPORT_EMAIL)}" data-support="mail">Contact support</a>
      <button type="button" class="text-button" data-support="close">Close</button></div>
  </section>`;
}

// ── Extra G: tab badge (a new next step or a new shared message) ─────────
export const BADGE_FLAG = 'dhashu.guruSeen';
const hash = (text) => { let h = 0; for (const c of String(text)) h = (h * 31 + c.charCodeAt(0)) | 0; return (h >>> 0).toString(36); };
// A short fingerprint (not readable text) of what would be new: the next step and shared conversations.
export function badgeKey(journey, navigator) {
  const step = journey?.next_action ? [journey.next_action.headline, journey.next_action.destination?.key] : [];
  const shared = (navigator?.discussions || []).map((d) => `${d.id}:${d.revision}`);
  return hash(JSON.stringify([step, shared]));
}
export function hasBadge(journey, navigator, store = globalThis.localStorage) {
  if (!journey?.next_action && !navigator) return false;
  try { return store?.getItem(BADGE_FLAG) !== badgeKey(journey, navigator); } catch { return false; }
}
export function markSeen(journey, navigator, store = globalThis.localStorage) {
  try { store?.setItem(BADGE_FLAG, badgeKey(journey, navigator)); } catch { /* storage blocked */ }
}
