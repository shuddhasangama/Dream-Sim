// feat-resume: what happens when the app goes to the background and comes back.
//
// Background: private screens are covered at once (also keeps them out of the
// OS app-switcher snapshot).
// Return: the session is checked BEFORE anything private is shown again —
// an access token that expired while away is refreshed first; if the session
// cannot be renewed (expired refresh, revoked, account locked) the member goes
// back to sign-in and the private screen is never re-shown. Only then is the
// current screen reloaded with fresh data.
// Calls are serialized: rapid background/foreground flips run one check at a time.

// cq-applock: with the optional app lock on, the member unlocks (biometrics / device PIN) on return
// according to "Lock DhaShu" (quick-fixes item 14: Immediately by default, or after 1 / 5 minutes; an
// expected hand-off DhaShu opened itself returns without locking), behind the same cover, before anything
// private is shown.
//
// Fix 5 ("Checking your session" for 1–5 minutes on reopen): the cover used to stay up until the token refresh
// (up to 4 tries of 15 s plus back-off on a slow network) AND the full screen reload had finished. Now the
// session check gets CHECK_MS; past that the member is still signed in (only a real refusal, 401 / revoked,
// ever signs out), the last screen is shown at once and the check and the refresh finish in the background.
// The cover lifts BEFORE the quiet reload, never after it. An unexpected error is not a refusal.
export const CHECK_MS = 3000;
export function createResumeGuard({session, isSignedIn, setCovered, onResumed, onSignedOut, appLock = null, onLocked = () => {}, checkMs = CHECK_MS}) {
  let chain = Promise.resolve();
  const lock = () => (typeof appLock === 'function' ? appLock() : appLock);   // may load later
  // true: signed in (or the answer is not in yet / the network is bad); false: the server refused the session.
  const verdict = () => Promise.resolve().then(() => session.resume()).then((ok) => ok !== false, (e) => !(e?.status === 401 || e?.status === 403));
  async function step(active) {
    if (!active) { lock()?.markHidden(); if (isSignedIn()) setCovered(true); return 'covered'; }
    if (!isSignedIn()) { setCovered(false); return 'signed-out'; }
    setCovered(true);
    const checking = verdict();
    let timer;
    const ok = await Promise.race([checking, new Promise((resolve) => { timer = setTimeout(() => resolve('slow'), checkMs); })]).finally(() => clearTimeout(timer));
    if (ok === false) { await onSignedOut(); setCovered(false); return 'expired'; }
    if (ok === 'slow') {
      // Still checking: a later refusal signs out then; anything else leaves the member where they are.
      checking.then(async (fine) => { if (!fine && isSignedIn()) { try { await onSignedOut(); } finally { setCovered(false); } } }).catch(() => {});
    }
    if (lock()?.needsUnlock()) {
      if (!(await lock().verify())) { await onLocked(); setCovered(false); return 'locked'; }
      lock().unlocked();
    }
    setCovered(false);   // the last screen, at once
    try { await onResumed(); } catch { /* the screen keeps its last copy; the next poll or pull refreshes */ }
    return 'resumed';
  }
  return {
    handle(active) {
      const next = chain.then(() => step(active), () => step(active));
      chain = next.catch(() => {});
      return next;
    },
  };
}
