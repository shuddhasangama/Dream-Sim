// Push batch (app): permission flow (ask once, after sign-up, with our explainer), token send
// (and again when it changes), sign-out removal, tap -> deep link, foreground -> toast.
import test from 'node:test';
import assert from 'node:assert/strict';
import {setup, sendToken, forget, linkFrom, settingsState, permission, _test} from '../src/push.js';

const TOKEN = 'fcm-' + 'x'.repeat(60);                 // synthetic
function memoryStorage() { const m = new Map(); return {getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; }
function plugin({state = 'prompt', grant = true} = {}) {
  const handlers = {}, calls = [];
  return {calls, handlers, PushNotifications: {
    checkPermissions: async () => ({receive: state}),
    requestPermissions: async () => { calls.push('request'); return {receive: grant ? 'granted' : 'denied'}; },
    addListener: async (name, fn) => { handlers[name] = fn; return {remove: async () => { delete handlers[name]; }}; },
    register: async () => { calls.push('register'); },
    createChannel: async () => {},
  }};
}
const session = () => { const posts = []; return {posts, post: async (path, body) => { posts.push([path, body]); return {}; }}; };

test('asks once with our explainer, then registers and sends the token', async () => {
  _test.reset();
  const p = plugin(), s = session(), storage = memoryStorage(), asked = [];
  const result = await setup({load: async () => p, session: s, storage, ask: async (sheet) => { asked.push(sheet.title); return true; }});
  assert.deepEqual(result, {enabled: true, reason: 'ok'});
  assert.equal(asked.length, 1);
  assert.match(asked[0], /notifications/i);
  assert.deepEqual(p.calls, ['request', 'register']);
  await p.handlers.registration({value: TOKEN});
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(s.posts, [['/api/v1/push/devices', {token: TOKEN, platform: 'android'}]]);
});

test('"Not now" is remembered: not asked again on the next launch', async () => {
  _test.reset();
  const storage = memoryStorage(); let asks = 0;
  const ask = async () => { asks += 1; return false; };
  assert.equal((await setup({load: async () => plugin(), session: session(), storage, ask})).reason, 'not_now');
  assert.equal((await setup({load: async () => plugin(), session: session(), storage, ask})).reason, 'not_asked');
  assert.equal(asks, 1);
});

test('never asks when not interactive (first open, before sign-up is finished)', async () => {
  _test.reset();
  let asks = 0;
  const r = await setup({load: async () => plugin(), session: session(), storage: memoryStorage(), ask: async () => { asks += 1; return true; }, interactive: false});
  assert.equal(r.reason, 'not_asked');
  assert.equal(asks, 0);
});

test('denied in phone settings: no prompt, Settings offers Open settings', async () => {
  _test.reset();
  const p = plugin({state: 'denied'});
  assert.equal((await setup({load: async () => p, session: session(), storage: memoryStorage(), ask: async () => true})).reason, 'denied');
  assert.deepEqual(p.calls, []);
  assert.equal(await permission(p.PushNotifications), 'denied');
  assert.deepEqual(settingsState({serverEnabled: true, osState: 'denied'}), {text: 'Push is off in your phone settings.', action: 'open_settings'});
  assert.equal(settingsState({serverEnabled: false, osState: 'granted'}).action, null);
});

test('the token is sent again only when it changes', async () => {
  _test.reset();
  const s = session(), storage = memoryStorage();
  assert.equal(await sendToken(s, TOKEN, storage), true);
  assert.equal(await sendToken(s, TOKEN, storage), false);
  assert.equal(await sendToken(s, TOKEN + 'new', storage), true);
  assert.equal(s.posts.length, 2);
});

test('sign-out removes this phone\'s token and never throws', async () => {
  _test.reset();
  const s = session(), storage = memoryStorage();
  await sendToken(s, TOKEN, storage);
  assert.equal(await forget(s, storage), true);
  assert.deepEqual(s.posts.at(-1), ['/api/v1/push/devices/remove', {token: TOKEN}]);
  assert.equal(storage.getItem(_test.TOKEN), null);
  const broken = {post: async () => { throw new Error('offline'); }};
  await sendToken(session(), TOKEN, storage);
  assert.equal(await forget(broken, storage), false);       // offline sign-out still completes
});

test('tap opens only dhashu:// deep links; foreground shows our toast', async () => {
  _test.reset();
  assert.equal(linkFrom({data: {link: 'dhashu://week'}}), 'dhashu://week');
  assert.equal(linkFrom({data: {link: 'https://evil.example'}}), null);
  assert.equal(linkFrom({data: {}}), null);
  const p = plugin({state: 'granted'}), opened = [], toasts = [];
  await setup({load: async () => p, session: session(), storage: memoryStorage(), ask: async () => true, openLink: (l) => opened.push(l), toast: (t) => toasts.push(t)});
  p.handlers.pushNotificationActionPerformed({notification: {data: {link: 'dhashu://verify'}}});
  p.handlers.pushNotificationReceived({title: 'DhaShu', body: 'Your verification is complete.'});
  assert.deepEqual(opened, ['dhashu://verify']);
  assert.deepEqual(toasts, ['Your verification is complete.']);
});

test('no plugin (web preview) or switched off: nothing happens, nothing throws', async () => {
  _test.reset();
  assert.equal((await setup({load: null})).reason, 'plugin_missing');
  assert.equal((await setup({env: {VITE_PUSH_ENABLED: '0'}, load: async () => plugin()})).reason, 'not_configured');
});
