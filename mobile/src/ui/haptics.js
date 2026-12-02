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
export function createHaptics({native, load = () => import('@capacitor/haptics'), win = globalThis, now = () => Date.now()} = {}) {
  let mod = null; const last = {};                       // per kind: one tap per action, a warning still follows
  const get = async () => { if (!native) return null; if (!mod) mod = await load(); return mod; };
  const reduced = () => { try { return !!win.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches; } catch { return false; } };
  const allowed = (kind) => {
    if (typingNow(win) || reduced()) return false;
    const t = now(); if (t - (last[kind] ?? -Infinity) < ONCE_MS) return false;
    last[kind] = t; return true;
  };
  const safely = (kind, fn) => async () => { if (!allowed(kind)) return; try { const m = await get(); if (m) await fn(m); } catch { /* no haptics on this device */ } };
  // quick-fixes item 7 extra (owner, 2 Dec): errors and failures NEVER vibrate. Only deliberate successful actions
  // (Send, Saved, an unlock, a member's own success moment) get ONE light tap. `medium` is the same light tap;
  // `warning` stays as a name for older callers but does nothing.
  const light = safely('tap', ({Haptics, ImpactStyle}) => Haptics.impact({style: ImpactStyle.Light}));
  return {tap: light, medium: light, warning: async () => {}};
}

// Which haptic (if any) a finished action earns. message: what the screen will show.
export function forOutcome({error, message}) {
  if (error) return null;                                // item 7 extra: a failure never vibrates
  if (/\b(saved|updated|confirmed|linked)\b/i.test(String(message || ''))) return 'tap';
  return null;
}
