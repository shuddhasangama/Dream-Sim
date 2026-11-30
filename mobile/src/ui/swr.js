// speed-verify: the decisions behind "show the last copy at once, refresh quietly" and the
// idle prefetch, kept pure so they are unit-tested (tests/speedVerify.test.js); main.js
// does the fetching and drawing.

// Opening a screen: with a last good copy, show it and refresh quietly (no skeleton);
// without one, this is a first visit: load it with the skeleton. Home always has its copy
// (the journey) once signed in.
export function openPlan({key, hasCopy}) {
  if (key === 'dashboard') return {showCopy: true, quiet: true, skeleton: false};
  return hasCopy ? {showCopy: true, quiet: true, skeleton: false} : {showCopy: false, quiet: false, skeleton: true};
}

// A quiet refresh result is applied only while the member is still on that screen, the app
// is not doing something else, and nothing is being edited (never overwrite their typing).
export function applyQuiet({stillHere, busy, editing}) {
  return !!stillHere && !busy && !editing;
}

// What a failed quiet refresh does: sign out on a refused session, keep the copy with the
// offline banner on a network failure, and otherwise keep the copy silently.
export function quietFailure({stillHere, kind, code, offline}) {
  if (!stillHere) return 'ignore';
  if (kind === 'auth' || code === 'account_locked' || code === 'session_revoked') return 'signout';
  return offline ? 'offline' : 'keep';
}

// Prefetch: the other main tabs that have no copy yet; never the screen being shown, never
// Home (its data comes with the journey), and nothing while busy or during signup.
export function prefetchTargets({tabs, has, current, busy, signup, signedIn}) {
  if (!signedIn || signup || busy) return [];
  return tabs.filter((k) => k !== 'dashboard' && k !== current && !has(k));
}
export const PREFETCH_IDLE_MS = 1200;
