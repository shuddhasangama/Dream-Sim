// ui-ux 16: haptics (@capacitor/haptics). Light tap on a confirmed save, medium on a
// match / lock-in / big moment, warning on an error. Never on scroll or keystrokes.
// Silent no-op on the web preview and whenever the plugin is unavailable.
// quick-fixes bug 7 (owner, 2 Dec: "the phone vibrates on every keystroke in Guru"): one guard for every
// call in the app. A haptic never fires from a typing event (input / keydown / keyup / beforeinput /
// composition), fires at most once per action (repeats within 600 ms are dropped), and stays off under
// reduced motion. The plugin's normal behaviour is kept, so the phone's own touch-feedback setting
// still decides (we never force a vibration).
const TYPING = new Set(['input', 'beforeinput', 'keydown', 'keyup', 'keypress', 'compositionstart', 'compositionupdate', 'compositionend', 'textInput']);
export const ONCE_MS = 600;
export function typingNow(win = globalThis) {
  const e = win.event;                                   // the event being dispatched right now (if any)
  return !!(e && TYPING.has(e.type));
}
// available: feature detection (is the native plugin there?); before(kind): runs right before the native call
// (the app shell leaves a crash breadcrumb there).
export function createHaptics({native, load = () => import('@capacitor/haptics'), win = globalThis, now = () => Date.now(), available = () => true, before = () => {}} = {}) {
  let mod = null; const last = {};                       // per kind: one tap per action, a warning still follows
  const get = async () => { if (!native || !available()) return null; if (!mod) mod = await load(); return mod; };
  const reduced = () => { try { return !!win.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches; } catch { return false; } };
  const allowed = (kind) => {
    if (typingNow(win) || reduced()) return false;
    const t = now(); if (t - (last[kind] ?? -Infinity) < ONCE_MS) return false;
    last[kind] = t; return true;
  };
  const safely = (kind, fn) => async () => { if (!allowed(kind)) return; try { const m = await get(); if (m?.Haptics) { before(kind); await fn(m); } } catch { /* no haptics on this device */ } };
  // Deliberate successful actions (Send, Saved, an unlock, a success moment) get ONE light tap; `medium` is the same.
  // dec3 phone fixes (owner, 3 Dec; deliberately changed from the 2 Dec "errors never vibrate"): a form that fails
  // validation or an action that fails gets ONE short error haptic (the platform's own error pattern). Same guards:
  // never while typing, once per action, off under reduced motion, and the phone's own vibration setting decides.
  const light = safely('tap', ({Haptics, ImpactStyle}) => Haptics.impact({style: ImpactStyle.Light}));
  const error = safely('error', ({Haptics, NotificationType}) => Haptics.notification({type: NotificationType.Error}));
  return {tap: light, medium: light, error, warning: error};
}

// Which haptic (if any) a finished action earns. message: what the screen will show.
export function forOutcome({error, message}) {
  if (error) return 'error';                             // dec3 phone fixes: a failure gets one short error haptic
  if (/\b(saved|updated|confirmed|linked)\b/i.test(String(message || ''))) return 'tap';
  return null;
}
