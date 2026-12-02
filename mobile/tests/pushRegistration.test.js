// push 6d (phone test 2 Dec): a member still in sign-up / verification never registered for push.
// Root cause: main.js only called startPush() after load() reached a finished member's Home; a member
// in sign-up returned earlier. These tests cover the registration flow for EVERY signed-in member:
// granted / denied / not now / token rotation / server not ready / registration error / sign-out.
// The native plugin and the server are fakes: no real Firebase.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {setup, sendToken, forget, _test} from '../src/push.js';

const TOKEN = 'fcm-' + 'r'.repeat(60), ROTATED = 'fcm-' + 's'.repeat(60);    // synthetic
const tick = () => new Promise((r) => setTimeout(r, 0));
function memoryStorage() { const m = new Map(); return {m, getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; }
function plugin({state = 'prompt', grant = true, failRegister = false} = {}) {
  const handlers = {}, calls = [];
  return {calls, handlers, PushNotifications: {
    checkPermissions: async () => ({receive: state}),
    requestPermissions: async () => { calls.push('request'); return {receive: grant ? 'granted' : 'denied'}; },
    addListener: async (name, fn) => { calls.push('listen:' + name); handlers[name] = fn; return {remove: async () => { delete handlers[name]; }}; },
    register: async () => { calls.push('register'); if (failRegister) handlers.registrationError?.({error: 'x'}); },
    createChannel: async () => {},
  }};
}
function server({registered = true} = {}) {
  const posts = [];
  return {posts, post: async (path, body) => { posts.push([path, body]); return path === '/api/v1/push/devices' ? {registered, push: registered ? 'ok' : 'not_configured'} : {}; }};
}

test('granted: listeners are attached before register(), and the token is saved on the server', async () => {
  _test.reset();
  const p = plugin({state: 'granted'}), s = server();
  const result = await setup({load: async () => p, session: s, storage: memoryStorage(), ask: async () => assert.fail('no explainer when already allowed')});
  assert.deepEqual(result, {enabled: true, reason: 'ok'});
  assert.ok(p.calls.indexOf('listen:registration') < p.calls.indexOf('register'));
  await p.handlers.registration({value: TOKEN}); await tick();
  assert.deepEqual(s.posts, [['/api/v1/push/devices', {token: TOKEN, platform: 'android'}]]);
});

test('every app start refreshes the token on the server (not only the first one)', async () => {
  const storage = memoryStorage(), s = server();
  for (let start = 0; start < 2; start += 1) {
    _test.reset();                                        // a new app process; storage survives
    const p = plugin({state: 'granted'});
    await setup({load: async () => p, session: s, storage, ask: async () => true});
    await p.handlers.registration({value: TOKEN}); await tick();
  }
  assert.equal(s.posts.filter(([path]) => path === '/api/v1/push/devices').length, 2);
});

test('the explainer comes first, then the system prompt; allow registers (also during sign-up)', async () => {
  _test.reset();
  const p = plugin(), s = server(), order = [];
  const ask = async (sheet) => { order.push('explainer'); assert.match(sheet.body, /verification is done/); assert.match(sheet.body, /match/); return true; };
  const wrapped = {...p.PushNotifications, requestPermissions: async () => { order.push('system'); return p.PushNotifications.requestPermissions(); }};
  assert.equal((await setup({load: async () => ({PushNotifications: wrapped}), session: s, storage: memoryStorage(), ask, interactive: true})).reason, 'ok');
  assert.deepEqual(order, ['explainer', 'system']);
});

test('denied at the system prompt: reported once without a token, never asked again', async () => {
  _test.reset();
  const storage = memoryStorage(), s = server(), reported = new Set(); let asks = 0;
  const ask = async () => { asks += 1; return true; };
  const first = plugin({grant: false});
  assert.equal((await setup({load: async () => first, session: s, storage, ask, reported})).reason, 'denied');
  await tick();
  assert.deepEqual(s.posts, [['/api/v1/push/devices/declined', {reason: 'denied'}]]);
  const again = plugin();                                 // the OS may say "prompt" again: we still do not nag
  assert.equal((await setup({load: async () => again, session: s, storage, ask, reported})).reason, 'denied');
  assert.equal(asks, 1);
  assert.deepEqual(again.calls, []);
  assert.equal(s.posts.length, 1);                        // the same refusal is not reported twice in one run
  assert.ok(!JSON.stringify(s.posts).includes('fcm-'));
});

test('"Not now" is reported as not_now and not asked again', async () => {
  _test.reset();
  const storage = memoryStorage(), s = server();
  assert.equal((await setup({load: async () => plugin(), session: s, storage, ask: async () => false})).reason, 'not_now');
  await tick();
  assert.deepEqual(s.posts, [['/api/v1/push/devices/declined', {reason: 'not_now'}]]);
  assert.equal((await setup({load: async () => plugin(), session: s, storage, ask: async () => assert.fail('asked twice')})).reason, 'not_asked');
});

test('a rotated token is sent again at once', async () => {
  _test.reset();
  const p = plugin({state: 'granted'}), s = server();
  await setup({load: async () => p, session: s, storage: memoryStorage(), ask: async () => true});
  await p.handlers.registration({value: TOKEN}); await tick();
  await p.handlers.registration({value: TOKEN}); await tick();      // same token in the same run: not resent
  await p.handlers.registration({value: ROTATED}); await tick();    // Firebase rotated it
  assert.deepEqual(s.posts.map(([, b]) => b.token), [TOKEN, ROTATED]);
});

test('a server that is not ready yet (registered:false) is tried again on the next token event', async () => {
  _test.reset();
  const storage = memoryStorage(), notReady = server({registered: false});
  assert.equal(await sendToken(notReady, TOKEN, storage), false);
  const ready = server();
  assert.equal(await sendToken(ready, TOKEN, storage), true);
  assert.equal(ready.posts.length, 1);
});

test('a registration error is reported as error', async () => {
  _test.reset();
  const s = server();
  const result = await setup({load: async () => plugin({state: 'granted', failRegister: true}), session: s, storage: memoryStorage(), ask: async () => true, reported: new Set()});
  await tick();
  assert.equal(result.reason, 'error');
  assert.deepEqual(s.posts, [['/api/v1/push/devices/declined', {reason: 'error'}]]);   // reported once, no token
});

test('sign-out removes this phone and the next member registers fresh', async () => {
  _test.reset();
  const storage = memoryStorage(), s = server();
  await sendToken(s, TOKEN, storage);
  assert.equal(await forget(s, storage), true);
  assert.deepEqual(s.posts.at(-1), ['/api/v1/push/devices/remove', {token: TOKEN}]);
  assert.equal(await sendToken(s, TOKEN, storage), true);           // next sign-in on this phone: sent again
});

test('main.js starts push for every signed-in member, before the sign-up early return', () => {
  const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
  const load = main.slice(main.indexOf('async function load()'));
  const start = load.indexOf('startPush();'), signupReturn = load.indexOf('if(needsSignup(journey?.user)){');
  assert.ok(start > 0 && start < signupReturn, 'startPush() must run before the sign-up branch returns');
  assert.match(main, /interactive: true\}\);/);
  assert.match(main, /await push\.forget\(session\)/);              // sign-out still removes the token
});
