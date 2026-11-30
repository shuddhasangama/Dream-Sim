// e2e-flow 8: push notifications hook — OFF by default (docs/PUSH_NOTIFICATIONS.md).
// Real push on Android needs Firebase: the client's google-services.json in
// android/app/, the official @capacitor/push-notifications plugin, VITE_PUSH_ENABLED=1
// at build time and DHASHU_PUSH_ENABLED=1 on the server. Until then the Settings screen
// stores the member's choices (GET/PUT /api/v1/settings/notifications) and says plainly
// that push is not switched on yet. Nothing here runs in today's builds.
export function pushConfigured(env = {}) {
  return String(env.VITE_PUSH_ENABLED || '') === '1';
}

// load: () => import('@capacitor/push-notifications'), passed in only once the plugin is
// installed (so today's bundle never references it). Returns what happened, never throws.
export async function enablePush({env = {}, load = null, onToken = () => {}} = {}) {
  if (!pushConfigured(env)) return {enabled: false, reason: 'not_configured'};
  if (!load) return {enabled: false, reason: 'plugin_missing'};
  try {
    const {PushNotifications} = await load();
    let status = await PushNotifications.checkPermissions();
    if (status.receive === 'prompt' || status.receive === 'prompt-with-rationale') status = await PushNotifications.requestPermissions();
    if (status.receive !== 'granted') return {enabled: false, reason: 'denied'};
    await PushNotifications.addListener('registration', ({value}) => onToken(value));
    await PushNotifications.register();
    return {enabled: true};
  } catch {
    return {enabled: false, reason: 'error'};
  }
}
