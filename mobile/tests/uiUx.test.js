// ui-ux batch: splash / no login flash, welcome, back button + exit confirm, toast,
// confirm sheet, unsaved-changes warning, offline last-good view, deep links, password
// eye, haptics, photo crop, gestures, skeletons, busy buttons, success moments.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {bootView, renderSplash, renderBootOffline, hideNativeSplash} from '../src/ui/splash.js';
import * as welcome from '../src/ui/welcome.js';
import {createToast, TOAST_MS} from '../src/ui/toast.js';
import {PRESETS, confirmAction, setConfirmImpl} from '../src/ui/confirmSheet.js';
import * as leaveGuard from '../src/leaveGuard.js';
import {decideBack} from '../src/ui/back.js';
import {parse, decide} from '../src/ui/deepLinks.js';
import {createLastGood, isOfflineError, renderBanner, BANNER} from '../src/ui/offline.js';
import {toggle} from '../src/ui/passwordEye.js';
import {createHaptics, forOutcome} from '../src/ui/haptics.js';
import {cropRect, cropToDataUrl, OUTPUT_PX} from '../src/ui/photoCrop.js';
import {isSwipeBack, pullDistance, shouldRefresh, EDGE_PX} from '../src/ui/gestures.js';
import {skeleton, SKELETON_KEYS} from '../src/ui/skeleton.js';
import {signature, isSaveLabel} from '../src/ui/press.js';
import * as success from '../src/ui/success.js';
import {ApiError} from '../src/session.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');

// ── 1. splash: login never flashes for a member with a valid session ───────
test('splash: start-up shows the splash, never sign-in, until the checks finish', () => {
  assert.equal(bootView({booting: true, signedIn: false}), 'splash');
  assert.equal(bootView({booting: true, signedIn: true}), 'splash');
  assert.equal(bootView({booting: false, signedIn: true}), 'app');
  assert.equal(bootView({booting: false, signedIn: false}), 'signin');                 // a real refusal
  assert.equal(bootView({booting: false, signedIn: false, bootError: 'offline'}), 'offline');   // bad network: still signed in
  assert.match(renderSplash(), /Checking your session…/);
  assert.match(renderSplash(), /aria-busy="true"/);
  const off = renderBootOffline('<b>No connection</b>', safe);
  assert.match(off, /You are still signed in/);
  assert.match(off, /id="boot-retry"/);
  assert.doesNotMatch(off, /<b>/);
});

test('splash: main.js keeps the splash up through restore + first load and only signs out on a refusal', () => {
  const main = read('src/main.js');
  assert.match(main, /async function boot\(\)\{\s*booting=true/);
  // Fix 5: start-up is time-boxed: after BOOT_WAIT_MS the splash gives way to "Still connecting" (bootSlow) while
  // start-up carries on; when it ends, the splash and the slow view are both cleared and the screen is drawn.
  assert.match(main, /BOOT_WAIT_MS=\d+/);
  assert.match(main, /Promise\.race\(\[work\.then\([^;]*pause\(BOOT_WAIT_MS\)/);
  assert.match(main, /booting=false;busy=false;bootSlow=true;render\(\)/);
  assert.match(main, /bootSlow=false;booting=false;busy=false;render\(\);openPendingLink\(\)/);
  assert.match(main, /const view = bootSlow \? 'offline' : bootView\(/);
  assert.match(main, /isOfflineError\(e\)&&\(restored\|\|session\.tokens\)\)\{journey=null;profile=null;bootError=/);
  assert.match(main, /if \(view === 'splash'\) \{ root\.innerHTML = renderSplash\(\); return; \}/);
  // The splash check runs before anything else is drawn (no sign-in markup can render first).
  const render = main.slice(main.indexOf('function render() {'));
  assert.ok(render.indexOf("view === 'splash'") < render.indexOf('signin()'));
});

test('splash: hiding the native splash is safe without the plugin', async () => {
  let hidden = null;
  await hideNativeSplash(async () => ({SplashScreen: {hide: async (o) => { hidden = o; }}}));
  assert.deepEqual(hidden, {fadeOutDuration: 200});
  await hideNativeSplash(async () => { throw new Error('not installed'); });   // no throw
});

// ── 2. welcome slides ───────────────────────────────────────────────────────
test('welcome: three skippable slides, a flag only, remembered', () => {
  assert.equal(welcome.SLIDES.length, 3);
  const store = new Map();
  const ls = {getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v)};
  assert.equal(welcome.seen(ls), false);
  welcome.markSeen(ls);
  assert.equal(welcome.seen(ls), true);
  assert.deepEqual([...store.entries()], [[welcome.SEEN_FLAG, '1']]);   // nothing personal stored
  assert.equal(welcome.seen({getItem() { throw new Error('blocked'); }}), true);   // never traps the member
  const first = welcome.render(0, safe), last = welcome.render(2, safe);
  assert.match(first, /id="welcome-skip"/);
  assert.match(first, /Next/);
  assert.doesNotMatch(first, /welcome-prev/);
  assert.match(last, /Get started/);
  assert.match(last, /welcome-prev/);
  for (const s of welcome.SLIDES) assert.ok(s.body.length < 140);
});

// ── 5. back button + exit confirm ──────────────────────────────────────────
test('back: closes what is on top, goes back, and asks before exiting from Home', () => {
  const base = {depth: 1, signedIn: true, currentKey: 'dashboard'};
  assert.equal(decideBack({...base, confirmOpen: true, sheetOpen: true}), 'close-confirm');
  assert.equal(decideBack({...base, cropperOpen: true}), 'close-cropper');
  assert.equal(decideBack({...base, successOpen: true}), 'close-success');
  assert.equal(decideBack({...base, sheetOpen: true}), 'close-sheet');
  assert.equal(decideBack({...base, flowOpen: true}), 'close-flow');
  assert.equal(decideBack({...base, editorOpen: true}), 'close-editor');
  assert.equal(decideBack({...base, depth: 3, currentKey: 'calendar'}), 'pop');
  assert.equal(decideBack({...base, currentKey: 'reach'}), 'home-tab');
  assert.equal(decideBack(base), 'exit');                                        // Home: "Exit DhaShu?"
  assert.equal(decideBack({depth: 1, signedIn: false, welcomeIndex: 2}), 'welcome-prev');
  assert.equal(decideBack({depth: 1, signedIn: false}), 'exit');
  assert.equal(decideBack({depth: 1, signedIn: false, otpOpen: true}), 'close-otp');
  assert.equal(decideBack({depth: 1, signedIn: false, signupStep: 2}), 'signup-prev');
  assert.equal(PRESETS.exit.title, 'Exit DhaShu?');
});

test('back: the hardware back and exit go through the shared confirm sheet, not window.confirm', () => {
  const main = read('src/main.js');
  assert.match(main, /App\.addListener\('backButton'/);
  assert.match(main, /confirmAction\(PRESETS\.exit\)/);
  for (const file of ['src/main.js', 'src/leaveGuard.js', 'src/screens/debrief.js', 'src/screens/guruNavigator.js']) {
    assert.doesNotMatch(read(file).replace(/\/\/.*$/gm, ''), /window\.confirm\(/, file);
  }
});

// ── 7. toast ────────────────────────────────────────────────────────────────
function fakeDoc() {
  const made = [];
  const el = () => {
    const classes = new Set(), attrs = new Map();
    const node = {textContent: '', id: '', className: '',
      classList: {add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c))},
      setAttribute: (k, v) => attrs.set(k, v), getAttribute: (k) => attrs.get(k), removeAttribute: (k) => { if (k === 'id') node.id = ''; attrs.delete(k); }};
    made.push(node); return node;
  };
  return {made, createElement: el, querySelector: () => null, body: {appendChild() {}}};
}
test('toast: one live region, shows once per message, hides itself, never an error', () => {
  const doc = fakeDoc(), timers = [];
  const t = createToast(doc, {setTimer: (fn, ms) => { timers.push({fn, ms}); return timers.length; }, clearTimer: () => {}});
  const el = t.element;
  assert.equal(el.getAttribute('role'), 'status');
  assert.equal(el.getAttribute('aria-live'), 'polite');
  t.sync('Saved ✓');
  assert.equal(el.textContent, 'Saved ✓');
  assert.equal(el.id, 'notice');
  assert.ok(t.visible);
  t.sync('Saved ✓');                                    // re-render: not shown again
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, TOAST_MS);
  timers[0].fn();                                       // auto-hide
  assert.equal(t.visible, false);
  t.clear();
  assert.equal(el.textContent, '');
  assert.equal(el.id, '');                              // no clash with the in-screen error notice
  t.lifted(true);
  assert.ok(el.classList.contains('above-tabbar'));     // never covers the tab bar
});

test('toast: errors stay in the screen as role=alert, confirmations go to the toast', () => {
  const main = read('src/main.js');
  assert.match(main, /message&&messageKind==='error'\?\(lastError\?errors\.render\(lastError,safe/);   // e2e-flow: catalogue words
  assert.match(read('src/errors.js'), /<div id="notice" role="alert" class="notice is-error error-card"/);
  assert.match(main, /if \(message && messageKind !== 'error'\) toast\.sync\(message\); else toast\.clear\(\);/);
  const css = read('src/ui.css');
  assert.match(css, /\.toast\.above-tabbar\{bottom:calc\(100px/);
});

// ── 8. confirm sheet ────────────────────────────────────────────────────────
test('confirm sheet: presets for every risky action, accessible markup', async () => {
  for (const key of ['discard', 'exit', 'signOut', 'deleteAccount', 'refresh']) {
    assert.ok(PRESETS[key].title && PRESETS[key].confirm && PRESETS[key].cancel, key);
  }
  assert.equal(PRESETS.deleteAccount.danger, true);
  const src = read('src/ui/confirmSheet.js');
  assert.match(src, /role="alertdialog" aria-modal="true" aria-labelledby="confirm-title"/);
  assert.match(src, /e\.key === 'Escape'/);
  assert.match(src, /e\.key !== 'Tab'/);                 // focus is trapped
  const seen = [];
  setConfirmImpl((o) => { seen.push(o.title); return false; });
  assert.equal(await confirmAction(PRESETS.signOut), false);
  setConfirmImpl(null);
  assert.deepEqual(seen, ['Sign out?']);
  const main = read('src/main.js');
  for (const preset of ['signOut', 'deleteAccount', 'refresh', 'discard']) assert.match(main, new RegExp(`PRESETS\\.${preset}`), preset);
});

// ── 10. unsaved changes ─────────────────────────────────────────────────────
test('unsaved changes: the guard asks with the confirm sheet and waits for the answer', async () => {
  leaveGuard.setAsk(() => Promise.resolve(false));
  leaveGuard.arm(() => true);
  const stay = leaveGuard.confirmLeave();
  assert.equal(typeof stay.then, 'function');
  assert.equal(await stay, false);
  assert.equal(leaveGuard.dirty(), true);                 // still guarded: nothing was lost
  leaveGuard.setAsk(() => Promise.resolve(true));
  assert.equal(await leaveGuard.confirmLeave(), true);
  assert.equal(leaveGuard.dirty(), false);
  leaveGuard.disarm();
  const main = read('src/main.js');
  assert.match(main, /async function okToLeave\(\)/);
  assert.match(main, /if \(!\(await okToLeave\(\)\)\) return;/);
  assert.match(read('src/screens/home.js'), /await leaveGuard\.confirmLeave\(\)/);
});

// ── 13. offline last-good view ─────────────────────────────────────────────
test('offline: last good copy in memory only, read-only banner with Retry', () => {
  const lg = createLastGood();
  lg.remember('reach', {count: 3});
  assert.deepEqual(lg.get('reach'), {count: 3});
  assert.equal(lg.get('week'), null);
  lg.clear();                                            // sign-out
  assert.equal(lg.size, 0);
  assert.equal(isOfflineError(new ApiError('Connection unavailable.', 0)), true);
  assert.equal(isOfflineError(new ApiError('Busy', 503)), true);
  assert.equal(isOfflineError(new ApiError('Nope', 403, 'forbidden')), false);
  assert.equal(isOfflineError(new ApiError('Bad', 400)), false);
  const html = renderBanner();
  assert.match(html, new RegExp(BANNER));
  assert.match(html, /id="offline-retry"/);
  // Never written to device storage.
  const src = read('src/ui/offline.js');
  assert.doesNotMatch(src, /localStorage|sessionStorage|indexedDB|Preferences/);
});

// ── 6. deep links ───────────────────────────────────────────────────────────
test('deep links: fixed destinations only; member screens still need sign-in', () => {
  assert.deepEqual(parse('dhashu://reach'), {kind: 'screen', key: 'reach'});
  assert.deepEqual(parse('dhashu://week'), {kind: 'screen', key: 'week'});
  assert.deepEqual(parse('dhashu://home'), {kind: 'screen', key: 'dashboard'});
  assert.deepEqual(parse('dhashu://'), {kind: 'screen', key: 'dashboard'});
  assert.deepEqual(parse('dhashu:///guru'), {kind: 'screen', key: 'guru'});
  assert.deepEqual(parse('dhashu://invite/abcde-23456'), {kind: 'invite', code: 'ABCDE-23456'});
  assert.equal(parse('dhashu://invite/<script>'), null);
  assert.equal(parse('dhashu://admin'), null);
  assert.equal(parse('https://evil.example/reach'), null);
  assert.equal(parse('javascript:alert(1)'), null);
  assert.equal(parse('not a url'), null);
  assert.equal(decide({kind: 'screen', key: 'reach'}, false), 'defer');          // sign in first
  assert.equal(decide({kind: 'screen', key: 'reach'}, true), 'open');
  assert.equal(decide({kind: 'invite', code: 'ABCDE-23456'}, false), 'signup');
  assert.equal(decide({kind: 'invite', code: 'ABCDE-23456'}, true), 'already-member');
  assert.equal(decide(null, true), 'ignore');
  const manifest = read('android/app/src/main/AndroidManifest.xml');
  assert.match(manifest, /<data android:scheme="dhashu" \/>/);
  assert.doesNotMatch(manifest, /android:host=|android:autoVerify/);              // no https App Link domain yet
});

// ── 18. password eye ────────────────────────────────────────────────────────
test('password eye: toggles the type, keeps autocomplete, labels the button', () => {
  const attrs = new Map();
  const input = {type: 'password', autocomplete: 'current-password', dataset: {}};
  const btn = {setAttribute: (k, v) => attrs.set(k, v), innerHTML: ''};
  assert.equal(toggle(input, btn), true);
  assert.equal(input.type, 'text');
  assert.equal(attrs.get('aria-label'), 'Hide password');
  assert.equal(attrs.get('aria-pressed'), 'true');
  assert.equal(input.autocomplete, 'current-password');
  assert.equal(toggle(input, btn), false);
  assert.equal(input.type, 'password');
  assert.equal(attrs.get('aria-label'), 'Show password');
  const web = read('../static/password-eye.js');
  assert.match(web, /'Show password'/);
  assert.match(web, /'Hide password'/);
  assert.match(read('../templates/signin.html'), /password-eye\.js[^>]+nonce/);
});

// ── 16. haptics ─────────────────────────────────────────────────────────────
test('haptics: light on save, medium on a match, warning on an error, silent on the web', async () => {
  const calls = [];
  const mod = {Haptics: {impact: async (o) => calls.push(['impact', o.style]), notification: async (o) => calls.push(['notify', o.type])},
    ImpactStyle: {Light: 'LIGHT', Medium: 'MEDIUM'}, NotificationType: {Warning: 'WARNING', Error: 'ERROR'}};
  const h = createHaptics({native: true, load: async () => mod});
  // Every success haptic is one light tap (medium is the same tap, so it is dropped as a repeat within the same
  // action). dec3 phone fixes (owner, 3 Dec; deliberately changed): an error gives one short error haptic.
  await h.tap(); await h.medium(); await h.warning();
  assert.deepEqual(calls, [['impact', 'LIGHT'], ['notify', 'ERROR']]);
  const web = createHaptics({native: false, load: async () => { throw new Error('must not load'); }});
  await web.tap();                                                               // no-op, no throw
  const broken = createHaptics({native: true, load: async () => ({Haptics: {impact: async () => { throw new Error('x'); }}, ImpactStyle: {}})});
  await broken.tap();                                                            // never throws
  assert.equal(forOutcome({error: true}), 'error');                           // dec3 phone fixes: one short error haptic
  assert.equal(forOutcome({message: 'Date preferences saved. Try again now.'}), 'tap');
  assert.equal(forOutcome({message: 'Loading'}), null);
  assert.equal(success.MOMENTS.lock_in.haptic, 'medium');
  // Never on scroll or keystrokes.
  const main = read('src/main.js');
  assert.doesNotMatch(main, /addEventListener\('(scroll|keydown|input)'[^\n]*haptics/);
});

// ── 17. photo crop ──────────────────────────────────────────────────────────
test('photo crop: square, zoomable, clamped, drawn on the device', () => {
  assert.deepEqual(cropRect({width: 4000, height: 3000}), {sx: 500, sy: 0, side: 3000});
  assert.deepEqual(cropRect({width: 3000, height: 4000, zoom: 2}), {sx: 750, sy: 1250, side: 1500});
  assert.deepEqual(cropRect({width: 3000, height: 4000, zoom: 2, x: -1, y: 1}), {sx: 0, sy: 2500, side: 1500});
  assert.deepEqual(cropRect({width: 1000, height: 1000, zoom: 99, x: 5}), cropRect({width: 1000, height: 1000, zoom: 3, x: 1}));
  assert.throws(() => cropRect({width: 0, height: 10}));
  let drawn = null;
  const canvas = {getContext: () => ({drawImage: (...a) => { drawn = a; }}), toDataURL: (type) => `data:${type};base64,AAA`};
  const url = cropToDataUrl({naturalWidth: 4000, naturalHeight: 3000}, {zoom: 1, x: 0, y: 0}, {canvasFactory: () => canvas});
  assert.equal(url, 'data:image/jpeg;base64,AAA');
  assert.equal(canvas.width, OUTPUT_PX);
  assert.deepEqual(drawn.slice(1), [500, 0, 3000, 3000, 0, 0, OUTPUT_PX, OUTPUT_PX]);
  const avatar = read('src/screens/avatar.js');
  assert.match(avatar, /const cropped=await crop\(image\.dataUrl\);/);
  assert.match(avatar, /if\(cropped\.length>2_800_000\)throw Error\('Photo too large'\);/);   // limit kept
});

// ── 5/14. gestures ──────────────────────────────────────────────────────────
test('gestures: edge swipe-back and pull-to-refresh thresholds', () => {
  assert.equal(isSwipeBack({x: 8, y: 300}, {x: 120, y: 310}), true);
  assert.equal(isSwipeBack({x: EDGE_PX + 30, y: 300}, {x: 200, y: 300}), false);   // not from the edge
  assert.equal(isSwipeBack({x: 8, y: 300}, {x: 60, y: 300}), false);              // too short
  assert.equal(isSwipeBack({x: 8, y: 300}, {x: 120, y: 420}), false);             // mostly vertical
  assert.equal(pullDistance({x: 100, y: 100}, {x: 100, y: 300}, 0) > 0, true);
  assert.equal(pullDistance({x: 100, y: 100}, {x: 100, y: 300}, 50), 0);           // page is scrolled
  assert.equal(pullDistance({x: 100, y: 100}, {x: 100, y: 50}, 0), 0);             // pushing up
  assert.equal(shouldRefresh(pullDistance({x: 0, y: 0}, {x: 0, y: 200}, 0)), true);
  assert.equal(shouldRefresh(pullDistance({x: 0, y: 0}, {x: 0, y: 40}, 0)), false);
});

// ── 11/12. skeletons and busy buttons ──────────────────────────────────────
test('skeletons for every first load; busy buttons say Saving…', () => {
  for (const key of ['dashboard', 'reach', 'week', 'guru', 'verify', 'settings']) assert.ok(SKELETON_KEYS.includes(key), key);
  const html = skeleton('reach');
  assert.match(html, /aria-hidden="true"/);
  assert.match(html, /role="status">Loading…/);
  assert.match(skeleton('unknown'), /data-skeleton="default"/);
  assert.equal(isSaveLabel('Save date preferences'), true);
  assert.equal(isSaveLabel('Saved'), false);
  const btn = {closest: () => btn, id: 'logout', textContent: 'Sign out'};
  assert.equal(signature({closest: () => btn}), '#logout');
  const form = {id: 'stats-form'};
  const anon = {closest: (sel) => (sel === 'form' ? form : anon), id: '', textContent: ' Save Stats '};
  assert.equal(signature(anon), 'form#stats-form button::Save Stats');
});

// ── 9. success moments ─────────────────────────────────────────────────────
test('success moments come only from server-confirmed changes', () => {
  const j = (over = {}, surfaces = []) => ({user: {bgv_status: 'pending', signup_submitted: false, ...over}, surfaces});
  assert.equal(success.detect({journey: null}, {journey: j()}), null);                          // first load
  assert.equal(success.detect({journey: j()}, {journey: j({bgv_status: 'verified'})}), 'verified');
  assert.equal(success.detect({journey: j()}, {journey: j({signup_submitted: true})}), 'signup_submitted');
  assert.equal(success.detect({journey: j()}, {journey: j({}, [{key: 'calendar', eligible: true}])}), 'lock_in');
  assert.equal(success.detect({journey: j(), week: {date_plan: {status: 'proposed'}}}, {journey: j(), week: {date_plan: {status: 'confirmed'}}}), 'date_confirmed');
  assert.equal(success.detect({journey: j(), week: {date_plan: {status: 'confirmed'}}}, {journey: j(), week: {date_plan: {status: 'confirmed'}}}), null);
  const html = success.render('lock_in', safe);
  assert.match(html, /It is a match/);
  assert.equal((html.match(/<button/g) || []).length, 1);                                         // one clear next action
});

// ── reduced motion and CSP ─────────────────────────────────────────────────
test('animations are short and switched off under reduced motion; no inline styles in markup', () => {
  const css = read('src/ui.css');
  assert.match(css, /@media \(prefers-reduced-motion:reduce\)/);
  for (const m of css.matchAll(/--ui-(fast|med):(\d+)ms/g)) assert.ok(Number(m[2]) <= 300, m[0]);
  for (const m of css.matchAll(/animation:[a-z-]+ (\d+)ms/g)) assert.ok(Number(m[1]) <= 300, m[0]);
  for (const f of ['splash', 'welcome', 'success', 'skeleton', 'confirmSheet', 'photoCrop', 'offline']) {
    assert.doesNotMatch(read(`src/ui/${f}.js`), /style="/, f);       // strict CSP: style-src 'self'
  }
  assert.doesNotMatch(css, /https?:\/\//);                           // no external requests
});
