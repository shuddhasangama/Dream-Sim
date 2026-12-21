// speed-verify: stale-while-revalidate, parallel loads, prefetch, read retries, the shared
// avatar placeholder, layout-matched skeletons and the render safety net.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import * as swr from '../src/ui/swr.js';
import {Session, ApiError} from '../src/session.js';
import {createLastGood} from '../src/ui/offline.js';
import {avatarMarkup, uploadPrompt, initialOf} from '../src/ui/avatar.js';
import {skeleton} from '../src/ui/skeleton.js';
import * as personal from '../src/screens/personal.js';

const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const vault = {read: async () => null, write: async () => {}, clear: async () => {}};

// ── stale-while-revalidate ──────────────────────────────────────────────────
test('first visit shows the skeleton; a revisit shows the last copy and refreshes quietly', () => {
  assert.deepEqual(swr.openPlan({key: 'reach', hasCopy: false}), {showCopy: false, quiet: false, skeleton: true});
  assert.deepEqual(swr.openPlan({key: 'reach', hasCopy: true}), {showCopy: true, quiet: true, skeleton: false});
  assert.deepEqual(swr.openPlan({key: 'dashboard', hasCopy: false}), {showCopy: true, quiet: true, skeleton: false});
});

test('a quiet refresh never lands on another screen, during other work, or over typing', () => {
  assert.equal(swr.applyQuiet({stillHere: true, busy: false, editing: false}), true);
  assert.equal(swr.applyQuiet({stillHere: false, busy: false, editing: false}), false);
  assert.equal(swr.applyQuiet({stillHere: true, busy: true, editing: false}), false);
  assert.equal(swr.applyQuiet({stillHere: true, busy: false, editing: true}), false);
});

test('a failed quiet refresh keeps the copy; offline shows the banner; a refused session signs out', () => {
  assert.equal(swr.quietFailure({stillHere: true, kind: 'auth'}), 'signout');
  assert.equal(swr.quietFailure({stillHere: true, kind: 'server', code: 'session_revoked'}), 'signout');
  assert.equal(swr.quietFailure({stillHere: true, kind: 'network', offline: true}), 'offline');
  assert.equal(swr.quietFailure({stillHere: true, kind: 'server', code: 'unknown'}), 'keep');
  assert.equal(swr.quietFailure({stillHere: false, kind: 'auth'}), 'ignore');
});

test('the last copy lives in memory only and is cleared at sign-out', () => {
  const lg = createLastGood();
  lg.remember('reach', {n: 1});
  assert.deepEqual(lg.get('reach'), {n: 1});
  lg.remember('reach', null);
  assert.equal(lg.get('reach'), null);
  lg.remember('week', {n: 2}); lg.clear();
  assert.equal(lg.size, 0);
  assert.doesNotMatch(read('src/ui/offline.js'), /localStorage|Preferences\.set/);
});

test('main.js uses these decisions for open, back and quiet refresh', () => {
  const main = read('src/main.js');
  assert.equal((main.match(/swr\.openPlan\(/g) || []).length, 2);            // navigateTo and goBack
  assert.match(main, /swr\.applyQuiet\(/);
  assert.match(main, /swr\.quietFailure\(/);
  assert.match(main, /swr\.prefetchTargets\(/);
});

// ── prefetch ────────────────────────────────────────────────────────────────
test('prefetch picks the other tabs without a copy, never Home or the current screen', () => {
  const has = (k) => k === 'week';
  const base = {tabs: ['dashboard', 'reach', 'week', 'guru'], has, current: 'reach', busy: false, signup: false, signedIn: true};
  assert.deepEqual(swr.prefetchTargets(base), ['guru']);
  assert.deepEqual(swr.prefetchTargets({...base, busy: true}), []);
  assert.deepEqual(swr.prefetchTargets({...base, signup: true}), []);
  assert.deepEqual(swr.prefetchTargets({...base, signedIn: false}), []);
  assert.ok(swr.PREFETCH_IDLE_MS >= 1000);                                    // only once the screen has settled
});

// ── parallel loads ──────────────────────────────────────────────────────────
test('Home loads in one parallel round, and boot checks the session alongside the version', () => {
  const main = read('src/main.js');
  const start = main.indexOf('async function load()');
  const load = main.slice(start, start + main.slice(start).search(/\r?\n\}\r?\n/));
  assert.match(load, /Promise\.all\(/);
  assert.doesNotMatch(load, /password\/status/);                              // the unused call is gone
  // the restore starts before the version check is waited on, so both run side by side, and (Fix 5) the
  // version check is time-boxed: start-up never waits on it for long
  const restoreAt = main.indexOf('const restoring=session.restore()');
  const versionWait = main.indexOf('await Promise.race([versionChecked,pause(VERSION_WAIT_MS)])');
  assert.ok(restoreAt > 0 && versionWait > 0 && restoreAt < versionWait);
  assert.match(main, /VERSION_WAIT_MS=\d+/);
});

test('reads retry only what can recover: network, timeout, 502/504 and a busy 503', async () => {
  const run = async (error) => {
    let calls = 0;
    const send = async () => {
      calls++;
      if (error.status === 0) throw new Error(error.code === 'timeout' ? 'timed out' : 'offline');
      return {status: error.status, data: {data: null, error: {code: error.code, message: error.message}}};
    };
    const s = new Session(send, vault, () => 0, {cookieAuth: true, sleep: async () => {}, getRetryMs: [1, 1]});
    await assert.rejects(s.get('/api/v1/week'));
    return calls;
  };
  assert.equal(await run(new ApiError('down', 0, 'network')), 3);
  assert.equal(await run(new ApiError('bad gateway', 502, '')), 3);
  assert.equal(await run(new ApiError('busy', 503, 'service_busy')), 3);
  assert.equal(await run(new ApiError('off', 503, 'guru_disabled')), 1);       // a configuration answer: same every time
  assert.equal(await run(new ApiError('nope', 404, 'not_found')), 1);
});

// ── default avatar ──────────────────────────────────────────────────────────
test('avatar: the photo when there is one, otherwise the initial or a silhouette; no external images', () => {
  assert.match(avatarMarkup({photo: '/api/v1/avatar/x.png', name: 'Asha'}, safe), /<img src="\/api\/v1\/avatar\/x.png"/);
  const initial = avatarMarkup({name: 'asha', size: 'sm'}, safe);
  assert.match(initial, /is-placeholder/); assert.match(initial, />A<\/span>$/);
  assert.match(avatarMarkup({name: ''}, safe), /<svg/);
  assert.equal(initialOf('  ̀x'), '');                                           // never a stray mark
  assert.doesNotMatch(read('src/ui/avatar.js'), /https?:\/\//);
});

test('avatar: "Please upload your profile picture" only while there is no picture, and it opens the upload flow', () => {
  assert.match(uploadPrompt(false, safe), /Please upload your profile picture/);
  assert.match(uploadPrompt(false, safe), /data-open-avatar/);
  assert.equal(uploadPrompt(true, safe), '');
  for (const file of ['src/screens/home.js', 'src/screens/settings.js']) {
    const src = read(file);
    assert.match(src, /uploadPrompt\(/, file);
    assert.match(src, /\[data-open-avatar\][^\n]*navigateTo\('avatar'\)/, file);
  }
});

// ── skeletons ───────────────────────────────────────────────────────────────
test('skeletons follow each screen layout and stop shimmering under reduced motion', () => {
  assert.match(skeleton('reach'), /sk-hero/);
  assert.match(skeleton('week'), /sk-days/);
  assert.match(skeleton('guru'), /sk-guru-head/);
  assert.match(skeleton('dashboard'), /sk-rings/);
  const css = read('src/ui.css') + read('src/style.css');
  assert.match(css, /@media \(prefers-reduced-motion:reduce\)\{\.sk:after\{animation:none!important/);
});

// ── bugs found while measuring ──────────────────────────────────────────────
test('Stats editor: a single stored ethnicity (older profiles) no longer crashes the screen', () => {
  for (const ethnicity of ['Tamil', ['Tamil', 'Telugu'], undefined, null]) {
    const html = personal.render({data: {ethnicity, ethnicity_options: ['Tamil', 'Telugu']}, safe});
    assert.match(html, /personal-form/);
  }
});

test('a screen that throws while drawing shows an error card with Retry instead of freezing', () => {
  const main = read('src/main.js');
  assert.match(main, /function safeRender\(/);
  assert.match(main, /screen \? safeRender\(screen, ctx, current\.key\)/);
  assert.match(main, /id="screen-retry"/);
});

// ── Part C: the keyboard never covers the field or its button ───────────────
import {keyboardTarget} from '../src/nav.js';
test('keyboard: shows the field and its button together when they fit, else centres the field', () => {
  const box = (top, bottom) => ({getBoundingClientRect: () => ({top, bottom})});
  const button = box(500, 548);
  const form = {querySelectorAll: () => [button]};
  const field = {...box(300, 348), closest: () => form};
  assert.deepEqual(keyboardTarget(field, 400), {el: button, block: 'end'});      // 548-300+32 = 280 ≤ 400
  assert.deepEqual(keyboardTarget(field, 250), {el: field, block: 'center'});     // too tall: the field wins
  const lone = {...box(300, 348), closest: () => null};
  assert.deepEqual(keyboardTarget(lone, 400), {el: lone, block: 'center'});
  assert.match(read('src/ui.css'), /body\.keyboard-open \.p-tabbar\{display:none/);
});

// ── Part B: automatic signup -> Home handoff ────────────────────────────────
import {createSignup} from '../src/signup.js';
function fakeSignup(states, {completeAnswer = {admitted: false}, completeError = null} = {}) {
  const calls = [];
  let i = 0;
  const session = {
    get: async (path) => { calls.push(['GET', path]); if (path === '/api/v1/signup/state/lite') return states[Math.min(i++, states.length - 1)]; return {}; },
    post: async (path) => { calls.push(['POST', path]); if (completeError) throw completeError; return completeAnswer; },
    catalog: async () => ({}),
  };
  globalThis.document ??= {activeElement: null, querySelector: () => null, querySelectorAll: () => []};
  const signup = createSignup({session, run: (fn) => fn(), safe, finish: async () => {}});
  return {signup, calls};
}
const at3 = {modern: true, next_step: 3, submitted: false, admitted: false, identity_confirmed: false};

test('handoff: stays while verification is incomplete; goes Home once the server admits the member', async () => {
  const {signup} = fakeSignup([at3, at3, {...at3, submitted: true, identity_confirmed: true, admitted: true}]);
  await signup.begin();
  assert.equal(signup.currentStep(), 3);
  assert.equal(await signup.handoff(), 'stay');
  assert.equal(await signup.handoff(), 'home');
});

test('handoff: submits the filled-in signup once identity is confirmed (server still checks everything)', async () => {
  const ready = {...at3, identity_confirmed: true};
  const {signup, calls} = fakeSignup([at3, ready], {completeAnswer: {admitted: true}});
  await signup.begin();
  assert.equal(await signup.handoff(1000), 'home');
  assert.deepEqual(calls.filter(([m]) => m === 'POST'), [['POST', '/api/v1/signup/complete']]);
});

test('handoff: a refused submit (e.g. payment pending) is retried at most once a minute', async () => {
  const ready = {...at3, identity_confirmed: true};
  const {signup, calls} = fakeSignup([at3, ready], {completeError: Object.assign(new Error('Pay first'), {status: 409})});
  await signup.begin();
  assert.equal(await signup.handoff(1000), 'stay');
  assert.equal(await signup.handoff(30000), 'stay');
  assert.equal(await signup.handoff(61001), 'stay');
  assert.equal(calls.filter(([m]) => m === 'POST').length, 2);
});

test('handoff wiring: the signup poller and every journey load leave signup when verified', () => {
  const main = read('src/main.js');
  assert.match(main, /await signup\.handoff\(\)==='home'/);
  assert.match(main, /if\(signupActive&&!needsSignup\(journey\?\.user\)\)\{signupActive=false;/);
});

test('DigiLocker calls wait longer than the 20 s server provider timeout; daily limit reads as tomorrow', async () => {
  assert.ok(read('src/main.js').includes('sessions/.test(path)?35000:15000'));
  const {waitTime} = await import('../src/errors.js');
  assert.equal(waitTime('Daily consent-link limit reached. Please contact support.'), 'until tomorrow');
});
