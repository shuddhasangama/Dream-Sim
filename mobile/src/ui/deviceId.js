// security Part 3: a random id for THIS app install (no hardware identifier, no personal data).
// Sent as X-DhaShu-Device so the server can apply per-device sign-in limits, bind a session to
// the phone that started it and tell the member when a new phone signs in.
const KEY = 'dhashu.deviceId';
const VALID = /^[A-Za-z0-9-]{16,64}$/;
export function deviceId(store = globalThis.localStorage, random = globalThis.crypto) {
  try {
    const saved = store?.getItem(KEY);
    if (saved && VALID.test(saved)) return saved;
    const fresh = random?.randomUUID ? random.randomUUID() : Array.from({length: 32}, () => Math.floor(Math.random() * 16).toString(16)).join('');
    store?.setItem(KEY, fresh);
    return fresh;
  } catch { return null; }
}
