// ui-ux 16: haptics (@capacitor/haptics). Light tap on a confirmed save, medium on a
// match / lock-in / big moment, warning on an error. Never on scroll or keystrokes.
// Silent no-op on the web preview and whenever the plugin is unavailable.
export function createHaptics({native, load = () => import('@capacitor/haptics')} = {}) {
  let mod = null;
  const get = async () => { if (!native) return null; if (!mod) mod = await load(); return mod; };
  const safely = (fn) => async () => { try { const m = await get(); if (m) await fn(m); } catch { /* no haptics on this device */ } };
  return {
    tap: safely(({Haptics, ImpactStyle}) => Haptics.impact({style: ImpactStyle.Light})),
    medium: safely(({Haptics, ImpactStyle}) => Haptics.impact({style: ImpactStyle.Medium})),
    warning: safely(({Haptics, NotificationType}) => Haptics.notification({type: NotificationType.Warning})),
  };
}

// Which haptic (if any) a finished action earns. message: what the screen will show.
export function forOutcome({error, message}) {
  if (error) return 'warning';
  if (/\b(saved|updated|confirmed|linked)\b/i.test(String(message || ''))) return 'tap';
  return null;
}
