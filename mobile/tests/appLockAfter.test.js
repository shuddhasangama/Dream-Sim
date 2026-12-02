// quick-fixes item 14 (owner, 2 Dec): App lock did not come back after the phone was locked and unlocked,
// because it only locked after MORE than 60 s away. "Lock DhaShu" is now Immediately (default) / After 1 minute /
// After 5 minutes, and a hand-off DhaShu opened itself (share sheet, Custom Tab, Razorpay…) returns without locking
// once. Plugins and app state are mocked; time is a fake clock.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createAppLock, LOCK_FLAG, LOCK_AFTER_KEY, LOCK_CHOICES, setActiveLock, expectExternal} from '../src/appLock.js';
import {createResumeGuard} from '../src/resume.js';
import {render as renderSettings, lockAfterChoice} from '../src/screens/settings.js';

const store = () => { const m = new Map(); return {getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), m}; };
const S = 1000, M = 60 * S;
function setup({choice = null, pass = true} = {}) {
  const clock = {t: 0};
  const s = store(); s.setItem(LOCK_FLAG, '1'); if (choice) s.setItem(LOCK_AFTER_KEY, choice);
  const prompts = [];
  const biometric = {isAvailable: async () => ({isAvailable: true}), verifyIdentity: async () => { prompts.push(clock.t); if (!pass) throw new Error('no'); }};
  const lock = createAppLock({biometric, store: s, now: () => clock.t});
  return {clock, s, lock, prompts};
}
const away = (lock, clock, ms) => { lock.markHidden(); clock.t += ms; return lock.needsUnlock(); };

test('Immediately (the default): leaving for 2 s locks on return', () => {
  const {lock, clock} = setup();
  assert.equal(lock.lockAfter(), 'immediately');
  assert.equal(away(lock, clock, 2 * S), true);
});

test('After 1 minute: 30 s does not lock, 61 s does', () => {
  const {lock, clock} = setup({choice: '1m'});
  assert.equal(away(lock, clock, 30 * S), false);
  assert.equal(away(lock, clock, 61 * S), true);
});

test('After 5 minutes: 4 min 59 s and exactly 5 min do not lock, 5 min 1 s does', () => {
  const {lock, clock} = setup({choice: '5m'});
  assert.equal(away(lock, clock, 5 * M - S), false);
  assert.equal(away(lock, clock, 5 * M), false);
  assert.equal(away(lock, clock, 5 * M + S), true);
  assert.deepEqual(LOCK_CHOICES, {immediately: 0, '1m': 60_000, '5m': 300_000});
});

test('expectExternal before the share sheet / Custom Tab / Razorpay: that return is not locked; the next leave is', () => {
  for (const [kind, ms] of [['share', 90 * S], ['digilocker', 9 * M], ['facecheck', 8 * M], ['razorpay', 9 * M]]) {
    const {lock, clock} = setup();
    lock.expectExternal(kind);
    assert.equal(away(lock, clock, ms), false, kind);                  // the hand-off DhaShu opened
    assert.equal(away(lock, clock, 2 * S), true, kind);                // a second, unexpected leave
  }
});

test('after the window the normal rule applies (2 min for most hand-offs, 10 min for DigiLocker / Razorpay)', () => {
  let {lock, clock} = setup();
  lock.expectExternal('share');
  assert.equal(away(lock, clock, 2 * M + S), true);                    // came back too late
  ({lock, clock} = setup());
  lock.expectExternal('razorpay');
  assert.equal(away(lock, clock, 10 * M + S), true);
  ({lock, clock} = setup());
  lock.expectExternal('share'); clock.t += 3 * M;                      // never left: the expectation expires unused
  assert.equal(away(lock, clock, 2 * S), true);
});

test('a nested hand-off never shortens the longer window (Razorpay, then the shared in-app browser)', () => {
  const {lock, clock} = setup();
  lock.expectExternal('razorpay'); lock.expectExternal('browser');
  assert.equal(away(lock, clock, 8 * M), false);
});

test('a cold start always locks, whatever the choice', () => {
  for (const choice of [null, '1m', '5m']) assert.equal(setup({choice}).lock.needsUnlock({opening: true}), true);
});

test('an existing member with the lock on and no saved choice gets Immediately; only the choice is stored', async () => {
  const {lock, s} = setup();
  assert.equal(s.getItem(LOCK_AFTER_KEY), null);
  assert.equal(lock.lockAfter(), 'immediately');
  assert.equal(lock.setLockAfter('5m'), true);
  assert.equal(lock.setLockAfter('10m'), false);                        // unknown choice refused
  assert.equal(s.getItem(LOCK_AFTER_KEY), '5m');
  assert.deepEqual([...s.m.keys()].sort(), [LOCK_AFTER_KEY, LOCK_FLAG].sort());   // nothing biometric stored
  assert.equal(await lock.setEnabled(false), true);
  assert.equal(s.m.size, 0);                                            // turning the lock off clears the choice too
});

test('resume guard: Immediately locks after a quick phone lock; the unlock prompt itself never loops', async () => {
  const {lock, clock, prompts} = setup();
  let resumed = 0, locked = 0;
  const covers = [];
  const guard = createResumeGuard({session: {resume: async () => true}, isSignedIn: () => true, setCovered: (v) => covers.push(v),
    onResumed: async () => { resumed++; }, onSignedOut: async () => {}, appLock: () => lock, onLocked: async () => { locked++; }});
  assert.equal(await guard.handle(false), 'covered');
  assert.equal(covers.at(-1), true);                                    // the private screen is covered at once while away
  clock.t += 3 * S;
  assert.equal(await guard.handle(true), 'resumed');                    // unlocked with the prompt
  assert.equal(prompts.length, 1);
  // The system prompt briefly left the app: those events arrive right after and must not prompt again.
  await guard.handle(false); clock.t += 1 * S;
  assert.equal(await guard.handle(true), 'resumed');
  assert.equal(prompts.length, 1);
  // A real leave later still locks.
  await guard.handle(false); clock.t += 10 * S;
  assert.equal(await guard.handle(true), 'resumed');
  assert.equal(prompts.length, 2);
  assert.equal(locked, 0); assert.equal(resumed, 3);
});

test('the shared expectExternal() helper forwards to the active lock (and is a no-op before it exists)', () => {
  setActiveLock(null);
  assert.doesNotThrow(() => expectExternal('share'));
  const {lock, clock} = setup();
  setActiveLock(lock);
  expectExternal('share');
  assert.equal(away(lock, clock, 30 * S), false);
  setActiveLock(null);
});

test('Settings: "Lock DhaShu" shows only while the lock is on, with the saved choice checked', () => {
  const safe = (v) => String(v ?? '');
  const html = lockAfterChoice({lockAfter: '5m'}, safe);
  assert.match(html, /role="radiogroup"/);
  assert.match(html, /Lock DhaShu/);
  assert.match(html, /value="5m" checked/);
  assert.doesNotMatch(html, /value="immediately" checked/);
  assert.match(lockAfterChoice({}, safe), /value="immediately" checked/);  // default
  const page = (settings) => renderSettings({data: {}, safe, settings, navigateTo: () => {}});
  const on = page({lockAvailable: true, lockEnabled: true, lockAfter: '1m'}), off = page({lockAvailable: true, lockEnabled: false});
  assert.match(on, /name="settings-lock-after" value="1m" checked/);
  assert.doesNotMatch(off, /settings-lock-after/);                       // hidden while the lock is off
});
