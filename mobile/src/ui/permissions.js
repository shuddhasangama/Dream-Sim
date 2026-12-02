// e2e-flow 10: explain before asking for a permission (camera for selfie / liveness /
// photo, biometrics for app lock), and handle "denied" and "denied forever" with a way to
// the phone's Settings. Uses the shared confirm sheet; nothing is stored.
import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {confirmAction} from './confirmSheet.js';

export const EXPLAIN = {
  camera: {title: 'Allow camera?', body: 'DhaShu uses your camera only when you take a selfie or a verification photo. Nothing is saved to your gallery.', confirm: 'Continue', cancel: 'Not now'},
  microphone: {title: 'Speak your message?', body: 'Your phone’s speech service turns what you say into text in the message box. You can edit it before sending. DhaShu never receives the audio.', confirm: 'Continue', cancel: 'Not now'},
  push: {title: 'Turn on notifications?', body: 'Allow notifications so we can tell you when your verification is done and when you have a match, and when your date is confirmed. The lock screen never shows names, places or private details. You can change each one in Settings.', confirm: 'Turn on', cancel: 'Not now'},
  notifications: {title: 'Allow reminders?', body: 'DhaShu can remind you the day before and one hour before a date, and before Guru renews. Reminders never show names or places on your lock screen.', confirm: 'Continue', cancel: 'Not now'},
  biometrics: {title: 'Use fingerprint or face?', body: 'App lock asks for your fingerprint, face or device PIN when you open DhaShu. Your biometrics never leave this phone.', confirm: 'Continue', cancel: 'Not now'},
};
export const DENIED = {
  camera: {title: 'Camera is blocked', body: 'To take a photo, allow Camera for DhaShu in your phone’s Settings: Apps › DhaShu › Permissions › Camera.', confirm: 'Open Settings', cancel: 'Not now'},
  microphone: {title: 'Microphone is blocked', body: 'To speak your message, allow Microphone for DhaShu in your phone’s Settings: Apps › DhaShu › Permissions › Microphone.', confirm: 'Open Settings', cancel: 'Not now'},
  biometrics: {title: 'Fingerprint or face is not set up', body: 'Set up a fingerprint, face or screen lock in your phone’s Settings, then turn on app lock again.', confirm: 'Open Settings', cancel: 'Not now'},
};

// Capacitor permission states -> what to do.
//   granted / limited                 -> go
//   prompt / prompt-with-rationale    -> explain, then ask the system
//   denied                            -> denied (first time or "don't ask again"): offer Settings
export function nextStep(state) {
  if (state === 'granted' || state === 'limited') return 'go';
  if (state === 'denied') return 'settings';
  return 'explain';
}

// camera: {checkPermissions, requestPermissions} (the @capacitor/camera plugin), or null on web.
export async function ensureCamera(camera, {ask = confirmAction, openSettings} = {}) {
  if (!camera?.checkPermissions) return true;                // web preview: the browser asks itself
  let state;
  try { state = (await camera.checkPermissions()).camera; } catch { return true; }
  let step = nextStep(state);
  if (step === 'go') return true;
  if (step === 'explain') {
    if (!(await ask(EXPLAIN.camera))) return false;
    expectExternal('permission');
    try { state = (await camera.requestPermissions({permissions: ['camera']})).camera; } catch { return false; }
    step = nextStep(state);
    if (step === 'go') return true;
    if (step === 'explain') return false;                    // dismissed the system prompt
  }
  if (await ask(DENIED.camera)) await openSettings?.();
  return false;
}

export async function explainBiometrics({ask = confirmAction} = {}) {
  return ask(EXPLAIN.biometrics);
}
export async function biometricsMissing({ask = confirmAction, openSettings} = {}) {
  if (await ask(DENIED.biometrics)) await openSettings?.();
}

// Opens this app's page in the phone's Settings (native plugin AppSettings, Android).
export async function openAppSettings(plugin) {
  try { await plugin?.open(); return true; } catch { return false; }
}
