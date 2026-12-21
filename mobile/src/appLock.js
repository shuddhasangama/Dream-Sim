// cq-applock (a): optional biometric app lock, and (b) privacy blur.
//
// App lock: OFF by default; the Settings switch is hidden when the device has no
// biometrics or device PIN. When on, DhaShu asks for fingerprint / face / device PIN on
// open and, when the member returns, according to "Lock DhaShu" (behind the resume.js cover).
// Only an on/off flag (and the member's "Lock DhaShu" choice, if they change it) is stored;
// biometric data never leaves the operating system, and nothing biometric is stored by DhaShu.
//
// quick-fixes item 14 (owner, 2 Dec; deliberately changed): it only locked after MORE than 60 s away, so a
// quick phone lock + unlock never locked it. "Lock DhaShu" is now Immediately (default) / After 1 minute /
// After 5 minutes. Immediately = any leave (screen off, home, app switch) locks on return. When DhaShu itself
// opens something that briefly leaves the app (biometric prompt, share sheet, Custom Tab, PayU, picker,
// permission dialog, calendar / maps), expectExternal(kind) lets that ONE return through without locking.
// Privacy: iOS shows a blur cover whenever the app resigns active; Android sets
// FLAG_SECURE (no screenshots, blank app-switcher thumbnail) on private screens only,
// i.e. while a member is signed in; the sign-in screen stays normal.

export const LOCK_AFTER_MS = 60_000;                       // "After 1 minute"
export const LOCK_FLAG = 'dhashu.appLock';
export const LOCK_AFTER_KEY = 'dhashu.appLock.after';
// The member's choice -> milliseconds away before the lock comes back (0 = any leave).
export const LOCK_CHOICES = {immediately: 0, '1m': LOCK_AFTER_MS, '5m': 5 * 60_000};
export const LOCK_CHOICE_LABELS = {immediately: 'Immediately', '1m': 'After 1 minute', '5m': 'After 5 minutes'};
// How long an expected hand-off may keep DhaShu away without locking (one return only).
export const EXTERNAL_WINDOWS = {digilocker: 10 * 60_000, facecheck: 10 * 60_000, payu: 15 * 60_000};
export const EXTERNAL_DEFAULT_MS = 2 * 60_000;
// BiometryType values from @capgo/capacitor-native-biometric (fingerprint, face, iris,
// device credential = PIN/pattern/password fallback).
const ALLOWED_TYPES = [3, 4, 5, 7];

export function createAppLock({biometric, store, now = () => Date.now()}) {
  let hiddenAt = null;
  let available = null;
  let expected = null;          // {kind, until}: one hand-off DhaShu itself started
  let externalAway = null;      // the current absence started inside an expected hand-off (its deadline)
  return {
    async isAvailable() {
      if (!biometric) return false;
      if (available !== null) return available;
      try { available = !!(await biometric.isAvailable({useFallback: true}))?.isAvailable; }
      catch { available = false; }
      return available;
    },
    isEnabled() {
      try { return store?.getItem(LOCK_FLAG) === '1'; } catch { return false; }
    },
    // "Lock DhaShu": the saved choice, or Immediately for a member who never chose (also existing members).
    lockAfter() {
      let value = null;
      try { value = store?.getItem(LOCK_AFTER_KEY); } catch { value = null; }
      return Object.hasOwn(LOCK_CHOICES, value) ? value : 'immediately';
    },
    setLockAfter(choice) {
      if (!Object.hasOwn(LOCK_CHOICES, choice)) return false;
      try { store.setItem(LOCK_AFTER_KEY, choice); } catch { return false; }
      return true;
    },
    // Call right BEFORE DhaShu opens something that leaves the app; the next return within the window is not locked.
    expectExternal(kind = 'other') {
      const until = now() + (EXTERNAL_WINDOWS[kind] ?? EXTERNAL_DEFAULT_MS);
      // A nested call (e.g. PayU, then the shared in-app browser helper) never shortens a longer window.
      expected = expected && now() <= expected.until && expected.until > until ? expected : {kind, until};
    },
    async verify() {
      this.expectExternal('biometric');   // the system prompt itself may briefly leave the app
      try {
        await biometric.verifyIdentity({reason: 'Unlock DhaShu', title: 'Unlock DhaShu', subtitle: 'Use your fingerprint, face or device PIN',
          useFallback: true, maxAttempts: 5, allowedBiometryTypes: ALLOWED_TYPES});
        return true;
      } catch { return false; }
      finally {
        // The leave/return the prompt caused is handled right after (the resume guard is serialized): keep the
        // expectation only a few seconds, so a real leave later is never excused.
        if (expected?.kind === 'biometric') expected.until = Math.min(expected.until, now() + 5_000);
      }
    },
    // Turning the lock on asks once first, so nobody locks themselves out by accident.
    async setEnabled(on) {
      if (on) {
        if (!(await this.isAvailable())) return false;
        if (!(await this.verify())) return false;
      }
      try { if (on) store.setItem(LOCK_FLAG, '1'); else { store.removeItem(LOCK_FLAG); store.removeItem(LOCK_AFTER_KEY); } } catch { return false; }
      return true;
    },
    markHidden() {
      hiddenAt = now();
      // An expected hand-off covers this ONE absence; the expectation is used up either way.
      externalAway = expected && hiddenAt <= expected.until ? expected.until : null;
      expected = null;
    },
    // On open (cold start): always. On return: per "Lock DhaShu", unless this absence was an expected hand-off
    // that came back within its window. Each return is decided once.
    needsUnlock({opening = false} = {}) {
      if (!this.isEnabled()) return false;
      if (opening) return true;
      if (hiddenAt === null) return false;
      const at = now(), external = externalAway !== null && at <= externalAway;
      externalAway = null;
      if (external) { hiddenAt = null; return false; }
      const after = LOCK_CHOICES[this.lockAfter()];
      return after === 0 ? true : at - hiddenAt > after;
    },
    unlocked() { hiddenAt = null; externalAway = null; },
  };
}

// quick-fixes item 14: one shared hand-off helper for every module. main.js registers the lock once it
// exists; before that (or on the web) it does nothing. Call it right BEFORE leaving the app on purpose.
let activeLock = null;
export function setActiveLock(lock) { activeLock = lock; }
export function expectExternal(kind = 'other') { try { activeLock?.expectExternal?.(kind); } catch { /* never block the hand-off */ } }

export function createPrivacy({plugin, platform}) {
  let current = null;
  return {
    // allowCapture: the owner's Admin switch "Block screenshots & screen recording" is OFF (journey/status
    // screen_protection: false). Then nothing is blocked or covered on any screen. Anything else keeps the block.
    async setPrivate(isPrivate, {allowCapture = false} = {}) {
      if (!plugin || (platform !== 'android' && platform !== 'ios')) return 'unsupported';
      const want = allowCapture === true ? false : platform === 'ios' ? true : !!isPrivate;   // iOS: always cover on resign-active
      if (want === current) return want ? 'on' : 'off';
      current = want;
      try {
        if (want) await plugin.enable({android: {preventScreenshots: true, privacyModeOnActivityHidden: 'splash', dimBackground: false},
          ios: {blurEffect: 'dark'}});
        else await plugin.disable();
      } catch { current = null; return 'failed'; }
      return want ? 'on' : 'off';
    },
  };
}
