// e2e-flow batch: error catalogue, settings, forgot password, permissions, version check,
// session-expiry return, locked/revoked screen, report a problem, network retries.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {describe, codeFor, memberSafe, waitTime, sentence, report, setReporter, CODES, ACTION_LABELS, render as renderError} from '../src/errors.js';
import * as settings from '../src/screens/settings.js';
import * as reportScreen from '../src/screens/report.js';
import {nextStep, ensureCamera, EXPLAIN, DENIED} from '../src/ui/permissions.js';
import {compare, needsUpdate, check, installedVersion, renderUpdate} from '../src/ui/versionCheck.js';
import {Session, ApiError, GET_RETRY_MS} from '../src/session.js';
import {sameOriginTransport} from '../src/localTransport.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');

// ── 4/6: catalogue rules ───────────────────────────────────────────────────
test('catalogue: every entry has a title, a message under 140 characters and one known action', () => {
  const entries = Object.entries(CODES);
  assert.ok(entries.length >= 200, 'covers the server codes plus client cases');
  for (const [code, e] of entries) {
    assert.ok(e.title && e.title.length <= 60, `${code}: title`);
    assert.ok(e.message && e.message.length <= 140, `${code}: message ${e.message?.length}`);
    assert.ok(ACTION_LABELS[e.action], `${code}: action ${e.action}`);
    assert.ok(/[.!?]$/.test(e.message), `${code}: a full sentence`);
    assert.doesNotMatch(`${e.title} ${e.message}`, /\b(signzy|razorpay|openai|msg91|sql|exception|traceback|null|undefined)\b|[a-z]+_[a-z]+/i, `${code}: member-safe words`);
  }
  for (const c of ['network', 'timeout', 'offline', 'rate_limited', 'server_error', 'maintenance', 'unknown', 'session_expired', 'session_revoked', 'update_required']) {
    assert.ok(CODES[c], `client case ${c}`);
  }
});

test('describe: network, timeout, 429 with wait time, 5xx, 503, unknown, and app-written messages', () => {
  assert.equal(describe(new ApiError('Connection unavailable. Check your internet and try again.', 0, 'network')).code, 'network');
  assert.equal(describe(new ApiError('Connection unavailable.', 0, 'timeout')).code, 'timeout');
  const limited = describe(new ApiError('Please wait 15 minutes before trying again.', 429, 'rate_limited'));
  assert.equal(limited.title, 'Please wait a moment');
  assert.match(limited.message, /wait 15 minutes/);
  assert.match(describe(new ApiError('Daily code limit reached for this number. Try again tomorrow.', 429, 'rate_limited')).message, /tomorrow/);
  assert.equal(describe(new ApiError('Request failed.', 500)).code, 'server_error');
  assert.equal(describe(new ApiError('Request failed.', 500, 'internal_error')).code, 'server_error');
  assert.equal(describe(new ApiError('Request failed.', 503)).code, 'maintenance');
  assert.equal(describe(new ApiError('Odd', 418)).code, 'unknown');
  assert.equal(describe(new ApiError('x', 401)).code, 'session_expired');
  const app = describe(new Error('Passwords do not match.'));
  assert.deepEqual([app.code, app.message, app.action], ['app', 'Passwords do not match.', null]);
  assert.equal(describe(new Error('TypeError: cannot read x_y of undefined')).code, 'unknown');   // never raw
});

test('describe: server wording only for field-level codes, and only when member-safe', () => {
  const field = describe(new ApiError('Enter +91 followed by exactly 10 digits. Only India is enabled.', 400, 'validation_error'));
  assert.equal(field.message, 'Enter +91 followed by exactly 10 digits. Only India is enabled.');
  const raw = describe(new ApiError('Invalid request: consent_version has the wrong type.', 422, 'validation_error'));
  assert.equal(raw.message, CODES.validation_error.message);                 // snake_case never shown
  const provider = describe(new ApiError('This signup rollout currently uses Signzy sandbox only.', 409, 'market_unavailable'));
  assert.doesNotMatch(provider.message, /Signzy|sandbox/);
  assert.equal(memberSafe('SELECT * FROM User'), false);
  assert.equal(memberSafe('Choose Bangalore, Delhi or Mumbai.'), true);
  assert.equal(waitTime('Please wait 1 minute'), '1 minute');
  assert.equal(sentence(new ApiError('x', 0, 'network')), 'No connection. ' + CODES.network.message);
});

test('render: one action button, escaped, role=alert; Retry only for loads', () => {
  const html = renderError(new ApiError('<b>x</b>', 0, 'network'), safe, {retry: true});
  assert.match(html, /role="alert"/);
  assert.equal((html.match(/<button/g) || []).length, 1);
  assert.match(html, /data-error-action="retry">Retry/);
  assert.doesNotMatch(renderError(new ApiError('x', 0, 'network'), safe, {retry: false}), /<button/);   // never resend a change
  assert.match(renderError(new ApiError('x', 403, 'account_locked'), safe), /Contact support/);
  assert.doesNotMatch(renderError(new ApiError('<script>', 400, 'validation_error'), safe), /<script>/);
});

test('report: only the code and status go to Sentry, never the message', () => {
  const sent = [];
  setReporter((e) => sent.push(e));
  report(new ApiError('Your phone +919876543210 is locked', 403, 'account_locked'));
  report(new ApiError('offline', 0, 'network'));                             // expected noise is not reported
  setReporter(null);
  assert.deepEqual(sent, [{code: 'account_locked', status: 403}]);
});

// ── 13: network ─────────────────────────────────────────────────────────────
test('network: reads retry with back-off on a bad network; changes are never resent', async () => {
  let calls = 0; const slept = [];
  const send = async (path, method) => { calls++; if (calls < 3) throw new Error('offline'); return {status: 200, data: {data: {ok: method}, error: null}}; };
  const s = new Session(send, {read: async () => null, write: async () => {}, clear: async () => {}}, () => 0, {cookieAuth: true, sleep: async (ms) => slept.push(ms)});
  assert.deepEqual(await s.get('/api/v1/journey/status'), {ok: 'GET'});
  assert.equal(calls, 3);
  assert.deepEqual(slept, GET_RETRY_MS);
  calls = 0;
  await assert.rejects(s.post('/api/v1/support/reports', {}), (e) => e.code === 'network');
  assert.equal(calls, 1);                                                    // POST: exactly once
});

test('network: the browser transport has a timeout on every request', async () => {
  let signal;
  const t = sameOriginTransport(async (_p, init) => { signal = init.signal; return new Promise((_, reject) => init.signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), {name: 'AbortError'})))); }, 20);
  await assert.rejects(t('/api/v1/journey/status'), /aborted/);
  assert.equal(signal.aborted, true);
  const s = new Session(t, {read: async () => null, write: async () => {}, clear: async () => {}}, () => 0, {cookieAuth: true, sleep: async () => {}, getRetryMs: []});
  await assert.rejects(s.get('/api/v1/journey/status'), (e) => e.code === 'timeout' && describe(e).code === 'timeout');
});

// ── 8: settings ─────────────────────────────────────────────────────────────
test('settings: grouped Account, Security, Privacy, Notifications, Help, About, Delete account', () => {
  const html = settings.render({safe, data: {phone: '+919876543210', passwordSet: true, notifications: {preferences: {matches: true, news: false}}},
    settings: {version: '1.0.0', build: '42', lockAvailable: true, lockEnabled: false, support: 'hello@dhashu.com', config: {privacy_url: 'https://example.org/privacy', terms_url: 'https://example.org/terms'}}});
  for (const h of ['Account', 'Security', 'Privacy', 'Notifications', 'Help', 'About', 'Delete account']) assert.match(html, new RegExp(`<h2[^>]*>${h}</h2>`), h);
  assert.match(html, /\+91 ••••• 3210/);                                     // phone masked
  assert.doesNotMatch(html, /9876543210/);
  assert.match(html, /Sign out of all devices/);
  assert.match(html, /id="settings-app-lock" role="switch"/);
  assert.match(html, /name="notify_matches" checked/);
  assert.doesNotMatch(html, /name="notify_news" checked/);                          // news off unless chosen
  assert.match(html, /mailto:hello@dhashu\.com/);
  assert.match(html, /id="settings-report"/);
  assert.match(html, /id="settings-version">1\.0\.0</);
  assert.match(html, /id="settings-build">42</);
  assert.match(html, /Privacy policy/);
  assert.match(html, /Push notifications are not switched on/);
  const noLinks = settings.render({safe, data: {phone: null, notifications: null, _notificationsError: true}, settings: {}});
  // dec3 phone fixes O3: no "will be linked here" hint any more; Legal & privacy is always shown, with our own
  // /privacy and /delete-account pages when the server sends no https link, and Terms only when set.
  assert.doesNotMatch(noLinks, /will be linked here/);
  assert.match(noLinks, /id="settings-privacy-policy" data-legal-url="\/privacy"/);
  assert.doesNotMatch(noLinks, /Terms of use/);
  assert.match(noLinks, /could not be loaded/);
  for (const [, a] of settings.FAQ) assert.ok(a.length <= 200);
});

test('settings: notification choices are saved and shown as Saved only when the server copy matches', async () => {
  const listeners = {};
  const form = {addEventListener: (ev, fn) => { listeners.submit = fn; }};
  const root = {querySelector: (sel) => (sel === '#settings-notifications' ? form : null), querySelectorAll: () => []};
  let patched = null, sent = null;
  globalThis.FormData = class { constructor() {} has(k) { return ['notify_matches', 'notify_dates'].includes(k); } };
  const ctx = {data: {notifications: {preferences: {}}}, patch: (n) => { patched = n; }, run: async (fn) => fn(),
    session: {put: async (_p, body) => { sent = body; return {preferences: {...body.preferences}}; }}};
  settings.bind(root, ctx);
  await listeners.submit({preventDefault() {}, target: {}});
  // forms 14 (kinds extended): the new guru_billing choice is sent too (unchecked in this fake form).
  assert.deepEqual(sent.preferences, {matches: true, dates: true, partner: false, verification: false, guru_billing: false, news: false});
  assert.equal(patched._notificationsSaved, true);
  ctx.session.put = async () => ({preferences: {matches: false}});           // server disagrees -> not "Saved"
  await listeners.submit({preventDefault() {}, target: {}});
  assert.equal(patched._notificationsSaved, false);
  assert.match(patched._notificationsErrorText, /could not be confirmed/);
});

// ── 9: forgot password ─────────────────────────────────────────────────────
test('forgot password: the sign-in screen offers a code, then a new password, with the server rate limits', () => {
  const main = read('src/main.js');
  assert.match(main, /First password \/ forgot password\? Use a code/);
  assert.match(main, /authIntent==='signup'\?await session\.requestCode\(phone,true\):await session\.recoveryCode\(phone\)/);
  assert.match(main, /passwordSetup=true/);
  assert.match(main, /autocomplete="new-password" minlength="12"/);
  assert.equal(describe(new ApiError('Please wait before requesting another code.', 429, 'rate_limited')).title, 'Please wait a moment');
});

// ── 10: permissions ─────────────────────────────────────────────────────────
test('permissions: explain first, then ask; denied (and denied for good) offers phone Settings', async () => {
  assert.equal(nextStep('granted'), 'go');
  assert.equal(nextStep('prompt'), 'explain');
  assert.equal(nextStep('prompt-with-rationale'), 'explain');
  assert.equal(nextStep('denied'), 'settings');
  const asked = [], opened = [];
  const ask = async (o) => { asked.push(o.title); return true; };
  // first time: explain, then the system prompt, granted
  assert.equal(await ensureCamera({checkPermissions: async () => ({camera: 'prompt'}), requestPermissions: async () => ({camera: 'granted'})}, {ask}), true);
  assert.deepEqual(asked, [EXPLAIN.camera.title]);
  // denied for good: straight to the Settings offer
  asked.length = 0;
  assert.equal(await ensureCamera({checkPermissions: async () => ({camera: 'denied'})}, {ask, openSettings: async () => opened.push(1)}), false);
  assert.deepEqual(asked, [DENIED.camera.title]);
  assert.equal(opened.length, 1);
  // "Not now" on the explanation: the system prompt is never shown
  let requested = false;
  assert.equal(await ensureCamera({checkPermissions: async () => ({camera: 'prompt'}), requestPermissions: async () => { requested = true; }}, {ask: async () => false}), false);
  assert.equal(requested, false);
  assert.equal(await ensureCamera(null), true);                                // web preview: browser asks itself
  assert.match(read('android/app/src/main/java/com/dhashu/app/AppSettings.java'), /ACTION_APPLICATION_DETAILS_SETTINGS/);
  assert.match(read('src/screens/avatar.js'), /if\(!\(await permit\(\)\)\)/);
  assert.match(read('src/screens/identity.js'), /if \(!\(await permit\(\)\)\)/);
});

// ── 11: version check ──────────────────────────────────────────────────────
test('version check: off when unset, compares numerically, never blocks on failure', async () => {
  assert.equal(compare('1.10.0', '1.9.9'), 1);
  assert.equal(compare('1.0', '1.0.0'), 0);
  assert.equal(needsUpdate('1.0.0', null), false);
  assert.equal(needsUpdate('1.0.0', '1.0.1'), true);
  assert.equal(needsUpdate('1.2.0', '1.0.1'), false);
  assert.deepEqual(await check({session: {catalog: async () => ({min_version: '2.0.0'})}, current: '1.0.0'}), {config: {min_version: '2.0.0'}, update: true});
  assert.deepEqual(await check({session: {catalog: async () => { throw new Error('down'); }}, current: '1.0.0'}), {config: null, update: false});
  assert.deepEqual(await installedVersion({native: true, getInfo: async () => ({version: '1.2.3', build: '45'}), fallback: {version: '1.0.0', build: 'dev'}}), {version: '1.2.3', build: '45'});
  assert.match(renderUpdate({storeUrl: 'https://play.example', safe, support: 'hello@dhashu.com'}), /Update DhaShu[\s\S]*id="update-open"/);
  const pkg = JSON.parse(read('package.json'));
  assert.match(read('android/app/build.gradle'), new RegExp(`versionName "${pkg.version.replaceAll('.', '\\.')}"`));   // one version everywhere
});

// ── 12: session expiry return; locked/revoked ──────────────────────────────
test('session: an expired session returns the member to the same screen; locked/revoked get a clear screen', () => {
  const main = read('src/main.js');
  assert.match(main, /pendingLink = \{kind:'screen', key:nav\.current\.key, params:nav\.current\.params\}/);
  assert.match(main, /const blocked = \['account_locked', 'session_revoked'\]\.includes\(e\?\.code\)/);
  assert.match(main, /if \(accountBlock && !signedIn\)/);
  assert.match(main, /Contact support<\/a>/);
  assert.equal(describe(new ApiError('Locked', 403, 'account_locked')).action, 'support');
  assert.equal(describe(new ApiError('x', 401, 'authentication_required')).action, 'signin');
});

// ── 16: report a problem ───────────────────────────────────────────────────
test('report a problem: checked before sending, typed text kept, privacy note, no screenshots', () => {
  assert.deepEqual(reportScreen.validate({category: 'bug', message: 'short'}), {message: 'Tell us a little more (at least 10 characters).'});
  assert.equal(reportScreen.validate({category: 'bug', message: 'The Week tab shows nothing.'}), null);
  assert.ok(reportScreen.validate({category: 'nope', message: 'The Week tab shows nothing.'}).category);
  const html = reportScreen.render({safe, data: {draft: {category: 'payment', message: '<b>kept</b>'}, _errors: {message: 'Tell us more.'}}});
  assert.match(html, /&lt;b&gt;kept&lt;\/b&gt;/);                            // typed text kept, escaped
  assert.match(html, /aria-invalid="true"/);
  assert.match(html, /value="payment" selected/);
  assert.match(html, /do not include passwords, ID numbers or bank details/);
  assert.match(html, /We do not take screenshots/);
  const src = read('src/screens/report.js');
  assert.doesNotMatch(src, /html2canvas|toDataURL|screenshot\(/i);
  assert.match(reportScreen.render({safe, data: {_sent: true}}), /Thank you/);
});

// ── A.3: ending a relationship from the app ────────────────────────────────
test('exit screen: explains first, then the server-run steps in order', async () => {
  const exitScreen = await import('../src/screens/exit.js');
  const intro = exitScreen.render({safe, data: {intro: true, params: {coupleId: 'c1'}}});
  assert.match(intro, /never shown to your partner/);
  assert.match(intro, /id="exit-start" class="danger"/);
  const started = exitScreen.render({safe, data: {id: 'c1:exit', status: 'interview', my_interview_complete: false, my_feedback: null}});
  assert.match(started, /I acknowledge the exit interview/);
  assert.doesNotMatch(started, /exit-feedback/);                                 // feedback only after the interview
  const feedback = exitScreen.render({safe, data: {id: 'c1:exit', status: 'feedback', my_interview_complete: true, my_feedback: null, cooloff_ends: 4102444800}});
  assert.match(feedback, /id="exit-feedback"/);
  assert.match(feedback, /Return to matching/);
  const main = read('src/main.js');
  assert.match(main, /exit: exitScreen/);
  assert.match(read('src/screens/relationship.js'), /navigateTo\('exit'/);
});
