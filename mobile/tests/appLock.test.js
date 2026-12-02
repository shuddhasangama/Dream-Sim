// cq-applock: biometric lock, privacy blur and certificate-pinning config rules.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, readFileSync, writeFileSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createAppLock, createPrivacy, LOCK_AFTER_MS, LOCK_FLAG, LOCK_AFTER_KEY} from '../src/appLock.js';
import {createResumeGuard} from '../src/resume.js';
import {androidNetworkConfig, applyAndroid, CONFIG_REF, iosPinnedDomains, parsePins, pinningPlan} from '../certPinning.js';

const store = () => { const m = new Map(); return {getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), m}; };
const bio = ({available = true, pass = true} = {}) => {
  const calls = [];
  return {calls, isAvailable: async (o) => { calls.push(['isAvailable', o]); return {isAvailable: available}; },
    verifyIdentity: async (o) => { calls.push(['verify', o]); if (!pass) throw new Error('cancelled'); }};
};

test('app lock is off by default and hidden without biometrics', async () => {
  const lock = createAppLock({biometric: bio({available: false}), store: store()});
  assert.equal(lock.isEnabled(), false);
  assert.equal(await lock.isAvailable(), false);
  assert.equal(await lock.setEnabled(true), false);
  assert.equal(lock.needsUnlock({opening: true}), false);
  assert.equal(await createAppLock({biometric: null, store: store()}).isAvailable(), false);
});

test('turning it on asks once, uses the device PIN fallback, and stores only a flag', async () => {
  const s = store(), b = bio();
  const lock = createAppLock({biometric: b, store: s});
  assert.equal(await lock.setEnabled(true), true);
  assert.deepEqual([...s.m.entries()], [[LOCK_FLAG, '1']]);   // nothing biometric is stored
  const verify = b.calls.find((c) => c[0] === 'verify')[1];
  assert.equal(verify.useFallback, true);
  assert.ok(verify.allowedBiometryTypes.includes(7));         // device credential (PIN) fallback
  assert.deepEqual(b.calls[0], ['isAvailable', {useFallback: true}]);
  assert.equal(await lock.setEnabled(false), true);
  assert.equal(s.m.size, 0);
  const refused = createAppLock({biometric: bio({pass: false}), store: s});
  assert.equal(await refused.setEnabled(true), false);
  assert.equal(refused.isEnabled(), false);
});

test('locks on open and after more than 60 s in the background, not before', async () => {
  let clock = 0;
  const s = store(); s.setItem(LOCK_FLAG, '1');
  // quick-fixes item 14 (owner, 2 Dec; deliberately changed): the default is now Immediately; this keeps the
  // 60 s boundary by choosing "After 1 minute" explicitly (same intent).
  s.setItem(LOCK_AFTER_KEY, '1m');
  const lock = createAppLock({biometric: bio(), store: s, now: () => clock});
  assert.equal(lock.needsUnlock({opening: true}), true);
  assert.equal(lock.needsUnlock(), false);
  lock.markHidden(); clock = LOCK_AFTER_MS;
  assert.equal(lock.needsUnlock(), false);                    // exactly 60 s: no
  clock = LOCK_AFTER_MS + 1;
  assert.equal(lock.needsUnlock(), true);
  lock.unlocked();
  assert.equal(lock.needsUnlock(), false);
});

test('resume asks to unlock behind the cover and never shows the screen when refused', async () => {
  let clock = 0, resumed = 0, locked = 0;
  const covers = [];
  const s = store(); s.setItem(LOCK_FLAG, '1');
  s.setItem(LOCK_AFTER_KEY, '1m');   // quick-fixes item 14: "After 1 minute" chosen, so 30 s away needs no prompt (same intent)
  let pass = false;
  const b = {isAvailable: async () => ({isAvailable: true}), verifyIdentity: async () => { if (!pass) throw new Error('no'); }};
  const lock = createAppLock({biometric: b, store: s, now: () => clock});
  const guard = createResumeGuard({session: {resume: async () => true}, isSignedIn: () => true, setCovered: (v) => covers.push(v),
    onResumed: async () => { resumed++; }, onSignedOut: async () => {}, appLock: () => lock, onLocked: async () => { locked++; }});
  await guard.handle(false); clock = 61_000;
  assert.equal(await guard.handle(true), 'locked');
  assert.equal(resumed, 0); assert.equal(locked, 1);
  await guard.handle(false); clock = 200_000; pass = true;
  assert.equal(await guard.handle(true), 'resumed');
  assert.equal(resumed, 1);
  await guard.handle(false); clock = 230_000;                  // 30 s away: no prompt
  assert.equal(await guard.handle(true), 'resumed');
  assert.equal(covers.at(-1), false);
});

test('privacy: Android FLAG_SECURE only on private screens; iOS blur always on', async () => {
  const calls = [];
  const plugin = {enable: async (c) => { calls.push(['enable', c]); return {success: true}; }, disable: async () => { calls.push(['disable']); return {success: true}; }};
  const android = createPrivacy({plugin, platform: 'android'});
  assert.equal(await android.setPrivate(false), 'off');
  assert.equal(await android.setPrivate(true), 'on');
  assert.equal(await android.setPrivate(true), 'on');          // no repeated native calls
  assert.deepEqual(calls.map((c) => c[0]), ['disable', 'enable']);
  assert.equal(calls[1][1].android.preventScreenshots, true);
  calls.length = 0;
  const ios = createPrivacy({plugin, platform: 'ios'});
  assert.equal(await ios.setPrivate(false), 'on');
  assert.equal(calls[0][1].ios.blurEffect, 'dark');
  assert.equal(await createPrivacy({plugin, platform: 'web'}).setPrivate(true), 'unsupported');
});

// ── certificate pinning ──────────────────────────────────────────────────
const PIN_A = Buffer.alloc(32, 1).toString('base64');
const PIN_B = Buffer.alloc(32, 2).toString('base64');
const API = 'https://api.example.test';

test('pinning is off when VITE_PINNED_SPKI is empty', () => {
  for (const env of [{}, {VITE_PINNED_SPKI: ''}, {VITE_PINNED_SPKI: '  '}]) {
    assert.deepEqual(pinningPlan({env, release: true, apiOrigin: API}), {enabled: false, pins: [], host: null, expires: null});
  }
});

test('pins need a backup, a valid format, and apply only to the API host', () => {
  assert.throws(() => pinningPlan({env: {VITE_PINNED_SPKI: PIN_A}, apiOrigin: API}), /backup pin/);
  assert.throws(() => parsePins('not-a-pin,' + PIN_A), /not a base64 SHA-256/);
  assert.throws(() => parsePins(`${PIN_A},${PIN_A}`), /twice/);
  assert.deepEqual(parsePins(`sha256/${PIN_A}, ${PIN_B}`), [PIN_A, PIN_B]);
  const plan = pinningPlan({env: {VITE_PINNED_SPKI: `${PIN_A},${PIN_B}`}, apiOrigin: API});
  assert.deepEqual(plan, {enabled: true, pins: [PIN_A, PIN_B], host: 'api.example.test', expires: null});
  const xml = androidNetworkConfig(plan);
  assert.match(xml, /<domain includeSubdomains="false">api\.example\.test<\/domain>/);
  assert.equal((xml.match(/<pin digest="SHA-256">/g) || []).length, 2);
  assert.equal((xml.match(/<domain /g) || []).length, 1);      // the API host only
  assert.deepEqual(Object.keys(iosPinnedDomains(plan).NSAppTransportSecurity.NSPinnedDomains), ['api.example.test']);
  assert.throws(() => pinningPlan({env: {VITE_PINNED_SPKI: `${PIN_A},${PIN_B}`}, apiOrigin: ''}), /VITE_API_BASE_URL/);
  assert.throws(() => pinningPlan({env: {VITE_PINNED_SPKI: `${PIN_A},${PIN_B}`, VITE_PINNED_SPKI_EXPIRES: 'soon'}, apiOrigin: API}), /YYYY-MM-DD/);
});

test('release builds refuse an empty or single-pin list only when pinning is explicitly on', () => {
  assert.throws(() => pinningPlan({env: {VITE_CERT_PINNING: '1'}, release: true, apiOrigin: API}), /at least two pins/);
  assert.equal(pinningPlan({env: {VITE_CERT_PINNING: '1'}, release: false, apiOrigin: API}).enabled, false);
  assert.equal(pinningPlan({env: {}, release: true, apiOrigin: API}).enabled, false);
  assert.equal(pinningPlan({env: {VITE_CERT_PINNING: '1', VITE_PINNED_SPKI: `${PIN_A},${PIN_B}`}, release: true, apiOrigin: API}).enabled, true);
});

test('the Android project is changed only while pinning is on, and restored when off', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pin-'));
  mkdirSync(join(dir, 'app/src/main/res/xml'), {recursive: true});
  const manifestPath = join(dir, 'app/src/main/AndroidManifest.xml');
  const original = '<manifest>\n    <application\n        android:allowBackup="false">\n    </application>\n</manifest>\n';
  writeFileSync(manifestPath, original);
  assert.equal(applyAndroid({enabled: false}, dir), 'off');
  assert.equal(readFileSync(manifestPath, 'utf8'), original);
  assert.equal(applyAndroid(pinningPlan({env: {VITE_PINNED_SPKI: `${PIN_A},${PIN_B}`}, apiOrigin: API}), dir), 'on');
  assert.ok(readFileSync(manifestPath, 'utf8').includes(CONFIG_REF));
  assert.ok(existsSync(join(dir, 'app/src/main/res/xml/network_security_config.xml')));
  assert.equal(applyAndroid({enabled: false}, dir), 'off');
  assert.equal(readFileSync(manifestPath, 'utf8'), original);
  assert.equal(existsSync(join(dir, 'app/src/main/res/xml/network_security_config.xml')), false);
});

test('the real Android manifest has no pinning while it is off (the default)', () => {
  const manifest = readFileSync(new URL('../android/app/src/main/AndroidManifest.xml', import.meta.url), 'utf8');
  assert.equal(manifest.includes(CONFIG_REF), false);
  const pkg = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
  assert.equal(pkg.dependencies['@capgo/capacitor-native-biometric'], '8.9.3');   // pinned versions
  assert.equal(pkg.dependencies['@capacitor/privacy-screen'], '2.0.1');
});
