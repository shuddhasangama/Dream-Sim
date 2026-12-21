// Push notifications (Firebase Cloud Messaging), Android first; iPhone code paths ready (APNs
// key still to be uploaded to Firebase by the client, docs/PUSH.md).
// - Ask once, after sign-in (also while sign-up / verification is still open: push 6d, 2 Dec — before,
//   only a finished member's Home ever asked, so a member in verification never registered), with our
//   shared explainer; a "Not now" or "Block" is remembered and never asked again (Settings only).
// - Every app start with permission granted registers again, so the server always has the current
//   token (sent once per start, and again whenever Firebase rotates it).
// - A refusal (not now / blocked / registration error) is reported to the server WITHOUT any token,
//   so the admin member page can say "Push: off (reason)".
// - Register: the FCM token goes to POST /api/v1/push/devices (bearer, the member's own); a new
//   token (Firebase rotates them) is sent again. Removed at sign-out and account deletion.
// - Tap: the notification's data.link (a dhashu:// deep link) opens the right screen.
// - Foreground: native alert and sound, plus the existing in-app text.
// The plugin is passed in (load), so the web preview and tests never need the native plugin.
import {expectExternal} from './appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {EXPLAIN, DENIED} from './ui/permissions.js';

const ASKED = 'dhashu.push.asked';
const TOKEN = 'dhashu.push.token';
let current = {token: null, sent: null, listeners: [], state: 'unknown'};

export function pushConfigured(env = {}) {
  return String(env.VITE_PUSH_ENABLED ?? '1') !== '0';      // on by default now that Firebase is set up
}

const store = (storage) => storage || globalThis.localStorage || {getItem() { return null; }, setItem() {}, removeItem() {}};

// The OS permission state as one word: granted | denied | prompt | unavailable.
export async function permission(plugin) {
  if (!plugin?.checkPermissions) return 'unavailable';
  try {
    const {receive} = await plugin.checkPermissions();
    return receive === 'granted' ? 'granted' : receive === 'denied' ? 'denied' : 'prompt';
  } catch { return 'unavailable'; }
}

// Called once sign-up is finished (and at each later launch for a signed-in member).
// ask: the shared confirm sheet. Returns {enabled, reason}; never throws.
// reported: a Set kept by the caller for the app run, so one refusal is reported once.
export async function setup(options = {}) {
  const seen = options.reported || new Set();
  const report = (reason) => {
    if (seen.has(reason)) return;
    seen.add(reason);
    try { options.session?.post?.('/api/v1/push/devices/declined', {reason})?.catch?.(() => {}); } catch { /* never blocks */ }
  };
  let result;
  try { result = await run({...options, report}); } catch { result = {enabled: false, reason: 'error'}; }
  if (['not_now', 'denied', 'error', 'unavailable'].includes(result.reason)) report(result.reason);
  return result;
}

// Push crash fix (Dec 2026): on Android, PushNotifications.register() throws natively when the default
// FirebaseApp is not initialised (a build without google-services.json), and Capacitor turns that into an
// app crash that no try/catch here can catch. So the native PushGuard plugin (MainActivity registers it) is
// asked first; register() and the permission prompt only happen when Firebase is ready.
// guard: the PushGuard plugin on Android; null where no check is needed (iPhone uses APNs, no Firebase).
export async function firebaseReady(guard) {
  if (!guard) return true;
  try { return (await withTimeout(guard.status(), NATIVE_MS))?.ready === true; } catch { return false; }
}

// Fix 4: no native push call may hang the app: each one gives up after a few seconds (push is then "unavailable").
export const NATIVE_MS = 8000;
export const TOKEN_MS = 20000;
export function withTimeout(promise, ms) {
  let timer;
  return Promise.race([Promise.resolve(promise), new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('push_timeout')), ms); })])
    .finally(() => clearTimeout(timer));
}

async function run({env = {}, load = null, guard = null, session, ask, toast = () => {}, openLink = () => {}, storage, interactive = true, report = () => {}, retry = false} = {}) {
  if (!pushConfigured(env)) return {enabled: false, reason: 'not_configured'};
  if (!load) return {enabled: false, reason: 'plugin_missing'};
  // Fix 4: Settings › Turn on notifications clears the native crash-loop breaker (the member asked again).
  if (guard && retry) { try { await withTimeout(guard.reset?.(), NATIVE_MS); } catch { /* status below decides */ } }
  if (!(await firebaseReady(guard))) return {enabled: false, reason: 'unavailable'};
  let PushNotifications;
  try { ({PushNotifications} = await load()); } catch { return {enabled: false, reason: 'plugin_missing'}; }
  const box = store(storage);
  let state;
  try { state = await withTimeout(permission(PushNotifications), NATIVE_MS); } catch { return {enabled: false, reason: 'unavailable'}; }
  current.state = state;
  if (state === 'prompt') {
    if (!interactive) return {enabled: false, reason: 'not_asked'};
    if (box.getItem(ASKED)) return {enabled: false, reason: box.getItem(ASKED) === 'denied' ? 'denied' : 'not_asked'};
    box.setItem(ASKED, '1');                                   // asked once: a "Not now" is respected
    if (!(await ask?.(EXPLAIN.push))) return {enabled: false, reason: 'not_now'};
    expectExternal('permission');
    try { state = (await PushNotifications.requestPermissions())?.receive === 'granted' ? 'granted' : 'denied'; } catch { state = 'denied'; }
    if (state === 'denied') box.setItem(ASKED, 'denied');      // blocked: never nag again (Settings only)
    current.state = state;
  }
  if (state !== 'granted') return {enabled: false, reason: state === 'denied' ? 'denied' : state};
  await removeListeners();
  try {
    current.listeners.push(await PushNotifications.addListener('registration', ({value}) => { sendToken(session, value, box).catch(() => {}); }));
    // Listeners are attached BEFORE register(), so the first token is never missed.
    let failed = false;
    current.listeners.push(await PushNotifications.addListener('registrationError', () => { failed = true; report('error'); }));
    current.listeners.push(await PushNotifications.addListener('pushNotificationReceived', (n) => toast(n?.body || n?.title || 'You have an update on DhaShu.')));
    current.listeners.push(await PushNotifications.addListener('pushNotificationActionPerformed', (action) => {
      const link = linkFrom(action?.notification);
      if (link) openLink(link);
    }));
    if (guard) {
      // Fix 4 (Android): the token comes from the native PushGuard, which wraps every Firebase call and creates the
      // channel itself; the Capacitor plugin's own register() is never called (it is not guarded natively).
      const answer = await withTimeout(guard.register(), TOKEN_MS);
      if (!answer?.token) return {enabled: false, reason: answer?.error === 'firebase_not_configured' || answer?.error === 'stopped_after_crash' ? 'unavailable' : 'error'};
      sendToken(session, answer.token, box).catch(() => {});
      return {enabled: true, reason: 'ok'};
    }
    try { await withTimeout(PushNotifications.createChannel?.({id: 'dhashu_updates', name: 'DhaShu updates', importance: 4, visibility: 0}), NATIVE_MS); } catch { /* optional */ }
    await withTimeout(PushNotifications.register(), TOKEN_MS);
    return failed ? {enabled: false, reason: 'error'} : {enabled: true, reason: 'ok'};
  } catch {
    return {enabled: false, reason: 'error'};
  }
}

// Only dhashu:// links are followed (a notification can never open an outside page).
export function linkFrom(notification) {
  const link = notification?.data?.link;
  return typeof link === 'string' && /^dhashu:\/\/[a-z]/.test(link) ? link : null;
}

// Sends the token once per app start and again whenever it changes (Firebase rotates tokens).
// push 6d: "already sent" is remembered in memory only, so every app start refreshes the server's
// copy; the stored token is kept just for sign-out. A server that answers registered:false (push not
// set up there yet) is not counted as sent, so the next start tries again.
// 4 Dec: launch and resume can both deliver the same token at once; while one POST for a token is
// on its way, a second call shares it instead of sending again (cleared when it settles).
const inFlight = new Map();
export async function sendToken(session, token, storage, platform = currentPlatform()) {
  if (!session || typeof token !== 'string' || token.length < 20) return false;
  const box = store(storage);
  current.token = token;
  if (current.sent === token) return false;
  if (inFlight.has(token)) return inFlight.get(token);
  const sending = (async () => {
    const answer = await session.post('/api/v1/push/devices', {token, platform});
    box.setItem(TOKEN, token);
    if (answer && answer.registered === false) return false;
    current.sent = token;
    return true;
  })().finally(() => inFlight.delete(token));
  inFlight.set(token, sending);
  return sending;
}

// Sign-out: this phone stops getting pushes for this member. Account deletion: the server removes
// every phone of the member itself. Never throws (signing out must always work).
export async function forget(session, storage) {
  const box = store(storage);
  const token = current.token || box.getItem(TOKEN);
  box.removeItem(TOKEN);
  current.token = null; current.sent = null;
  await removeListeners();
  if (!session || !token) return false;
  try { await session.post('/api/v1/push/devices/remove', {token}); return true; } catch { return false; }
}

async function removeListeners() {
  for (const l of current.listeners.splice(0)) { try { await l?.remove?.(); } catch { /* already gone */ } }
}

function currentPlatform() {
  try { return globalThis.Capacitor?.getPlatform?.() === 'ios' ? 'ios' : 'android'; } catch { return 'android'; }
}

// Settings: one line about this phone's push state, and whether to offer "Open settings".
export function settingsState({serverEnabled, osState, failed = false}) {
  if (failed) return {text: 'Notifications are unavailable right now. Please try again later.', action: 'enable'};
  if (!serverEnabled) return {text: 'Push notifications are not switched on yet. Your choices are saved and will be used as soon as they are.', action: null};
  if (osState === 'denied') return {text: 'Push is off in your phone settings.', action: 'open_settings'};
  if (osState === 'granted') return {text: 'Push notifications are on for this phone.', action: null};
  if (osState === 'unavailable') return {text: 'Push notifications work in the DhaShu app on your phone.', action: null};
  return {text: 'Push notifications are off for this phone.', action: 'enable'};
}

export const _test = {reset() { current = {token: null, sent: null, listeners: [], state: 'unknown'}; inFlight.clear(); }, ASKED, TOKEN, DENIED};
