// cq-applock (a): optional biometric app lock, and (b) privacy blur.
//
// App lock: OFF by default; the Settings switch is hidden when the device has no
// biometrics or device PIN. When on, DhaShu asks for fingerprint / face / device PIN on
// open and after more than 60 s in the background (behind the resume.js cover). Only an
// on/off flag is stored; biometric data never leaves the operating system, and nothing
// biometric is stored by DhaShu.
// Privacy: iOS shows a blur cover whenever the app resigns active; Android sets
// FLAG_SECURE (no screenshots, blank app-switcher thumbnail) on private screens only,
// i.e. while a member is signed in; the sign-in screen stays normal.

export const LOCK_AFTER_MS = 60_000;
export const LOCK_FLAG = 'dhashu.appLock';
// BiometryType values from @capgo/capacitor-native-biometric (fingerprint, face, iris,
// device credential = PIN/pattern/password fallback).
const ALLOWED_TYPES = [3, 4, 5, 7];

export function createAppLock({biometric, store, now = () => Date.now()}) {
  let hiddenAt = null;
  let available = null;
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
    async verify() {
      try {
        await biometric.verifyIdentity({reason: 'Unlock DhaShu', title: 'Unlock DhaShu', subtitle: 'Use your fingerprint, face or device PIN',
          useFallback: true, maxAttempts: 5, allowedBiometryTypes: ALLOWED_TYPES});
        return true;
      } catch { return false; }
    },
    // Turning the lock on asks once first, so nobody locks themselves out by accident.
    async setEnabled(on) {
      if (on) {
        if (!(await this.isAvailable())) return false;
        if (!(await this.verify())) return false;
      }
      try { on ? store.setItem(LOCK_FLAG, '1') : store.removeItem(LOCK_FLAG); } catch { return false; }
      return true;
    },
    markHidden() { hiddenAt = now(); },
    // On open (cold start) or after more than LOCK_AFTER_MS in the background.
    needsUnlock({opening = false} = {}) {
      if (!this.isEnabled()) return false;
      if (opening) return true;
      return hiddenAt !== null && now() - hiddenAt > LOCK_AFTER_MS;
    },
    unlocked() { hiddenAt = null; },
  };
}

export function createPrivacy({plugin, platform}) {
  let current = null;
  return {
    async setPrivate(isPrivate) {
      if (!plugin || (platform !== 'android' && platform !== 'ios')) return 'unsupported';
      const want = platform === 'ios' ? true : !!isPrivate;   // iOS: always cover on resign-active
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
