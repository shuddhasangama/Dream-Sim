// quick-fixes item 13: the premium lock screen. The biometric prompt is mocked; the lock rule itself
// (appLock.js, item 14) is unchanged and covered by appLock.test.js / appLockAfter.test.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createLockFlow, firstName, render, bind, resetForTests, MESSAGES, FALLBACK_AFTER} from '../src/screens/lockScreen.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
function deps(over = {}) {
  const calls = {verify: 0, unlocked: 0, haptic: 0, updates: []};
  const d = {calls, wait: async () => {}, reducedMotion: () => false, isAvailable: async () => true,
    verify: async () => { calls.verify += 1; return true; }, onUnlocked: async () => { calls.unlocked += 1; },
    haptic: () => { calls.haptic += 1; }, update: (s) => calls.updates.push(s.kind), ...over};
  return d;
}

test('the system prompt opens by itself once per lock episode', async () => {
  const flow = createLockFlow(1), d = deps();
  await flow.autoPrompt(d); await flow.autoPrompt(d);
  assert.equal(d.calls.verify, 1);
});

test('success: unlocked, the app renders (onUnlocked), one light haptic, shackle state', async () => {
  const flow = createLockFlow(1), d = deps();
  assert.equal(await flow.attempt(d), true);
  assert.equal(d.calls.unlocked, 1); assert.equal(d.calls.haptic, 1);
  assert.deepEqual(d.calls.updates, ['busy', 'success']);
  assert.equal(await flow.attempt(d), false);                 // done: never asks again
  assert.equal(d.calls.verify, 1);
});

test('cancel or fail: calm message, no unlock; after 3 tries or without biometrics, the phone-PIN line', async () => {
  const flow = createLockFlow(2), d = deps({verify: async () => { d.calls.verify += 1; return false; }});
  assert.equal(await flow.attempt(d), false);
  assert.equal(flow.state.message, MESSAGES.failed);
  assert.equal(flow.state.message, 'Not unlocked. Try again.');
  assert.equal(d.calls.unlocked, 0);
  for (let i = 1; i < FALLBACK_AFTER; i += 1) await flow.attempt(d);
  assert.equal(flow.state.message, 'Use your phone PIN, or sign out and sign in again.');
  const gone = createLockFlow(3), g = deps({verify: async () => false, isAvailable: async () => false});
  await gone.attempt(g);
  assert.equal(gone.state.kind, 'fallback');                  // biometrics changed / removed on the phone
  const thrown = createLockFlow(4), t = deps({verify: async () => { throw new Error('plugin'); }});
  assert.equal(await thrown.attempt(t), false);               // a plugin error is a calm "not unlocked"
  assert.equal(thrown.state.kind, 'failed');
});

test('no double prompt on a double tap', async () => {
  let release;
  const flow = createLockFlow(5), d = deps({verify: () => { d.calls.verify += 1; return new Promise((r) => { release = r; }); }});
  const first = flow.attempt(d), second = flow.attempt(d);
  assert.equal(await second, false);
  release(true); await first;
  assert.equal(d.calls.verify, 1);
});

test('first name only: never the full name, phone or anything else; escaped', () => {
  assert.equal(firstName('Saravana Kumar'), 'Saravana');
  assert.equal(firstName('  '), ''); assert.equal(firstName(null), '');
  assert.equal(firstName('9876543210'), '');                   // a number is not a name
  resetForTests();
  const html = render({name: 'Saravana Kumar', safe, episode: 9});
  assert.match(html, /Welcome back, Saravana</);
  assert.doesNotMatch(html, /Kumar/);
  assert.match(render({name: '', safe, episode: 9}), /<h1[^>]*>Welcome back<\/h1>/);
  const hostile = render({name: '<img src=x onerror=1>', safe, episode: 9});
  assert.doesNotMatch(hostile, /<img|onerror|src=x/);                       // no tag or attribute leaks through
  assert.match(html, /Unlock with your fingerprint, face or phone PIN/);
  assert.match(html, /data-icon|icon-fingerprint/);
  assert.match(html, /role="status"/);
});

test('bind: Unlock tries again, Sign out hands over to the confirm (never signs out directly), heading focused', async () => {
  resetForTests();
  const listeners = {}, focused = [];
  const el = (id) => ({addEventListener: (type, fn) => { listeners[id] = fn; }, focus: () => focused.push(id)});
  const root = {querySelector: (sel) => ({'#app-unlock': el('unlock'), '#lock-signout': el('signout'), '#lock-title': el('title')})[sel] || null};
  let signOutAsked = 0;
  const d = deps({episode: 11, signOut: () => { signOutAsked += 1; }, verify: async () => false});
  const flow = bind(root, d);
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(focused, ['title']);
  assert.equal(flow.state.prompted, true);
  listeners.signout(); assert.equal(signOutAsked, 1);
  listeners.unlock(); await new Promise((r) => setTimeout(r, 0));
  assert.equal(flow.state.failures >= 1, true);
});
