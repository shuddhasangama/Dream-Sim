// 4 Dec bug batch (owner phone test): the Home greeting without a name, the push token sent
// twice at once, and the DigiLocker screen's one clear button.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render as renderHome, greetingTitle, resetHomeMotion} from '../src/screens/home.js';
import {sendToken, _test as pushTest} from '../src/push.js';
import {render as renderDigilocker, bind as bindDigilocker} from '../src/digilocker.js';

const safe = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const homeCtx = (displayName, over = {}) => ({
  journey: {user: {user_id: 'u-greet', display_name: displayName, bgv_status: 'verified'}},
  folds: {vision: {data: {goals: [{key: 'Intimacy', stance: ['Emotional']}, {key: 'Kids', stance: ['Adoption']}], template_label: 'Family'}},
    chemistry: {data: {activities: {a: 'good', b: 'good', c: 'no'}, min_activities: 5}}},
  statsSummary: {rows: [{key: 'age', value: 30}, {key: 'diet', value: 'Vegetarian'}, {key: 'education', value: ''}]},
  weekSummary: null, safe, busy: false, ...over,
});
const title = (html) => html.match(/<h1 class="h-title">([^<]*)<\/h1>/)[1];

// ── 1. Greeting ─────────────────────────────────────────────────────────────
test('greeting: a real first name keeps "Name, your profile is …"', () => {
  resetHomeMotion();
  assert.equal(title(renderHome(homeCtx('Asha Rao'))), 'Asha, your profile is 1 of 3 complete');
  assert.deepEqual(greetingTitle('Asha Rao', 3), {name: 'Asha', words: 'your profile is complete'});
  assert.equal(title(renderHome(homeCtx('<b>Mi</b> X'))), '&lt;b&gt;Mi&lt;/b&gt;, your profile is 1 of 3 complete');   // still escaped
});

test('greeting: no name drops the name and the comma ("Your profile is …")', () => {
  for (const missing of [undefined, null, '', '   ', 'there', 'There', 'Your', 'your name']) {
    resetHomeMotion();
    assert.equal(title(renderHome(homeCtx(missing))), 'Your profile is 1 of 3 complete', String(missing));
    assert.deepEqual(greetingTitle(missing, 3), {name: '', words: 'Your profile is complete'});
    assert.deepEqual(greetingTitle(missing, 2), {name: '', words: 'Your profile is 2 of 3 complete'});
  }
});

// ── 5. Push: the same token is not POSTed twice at once ─────────────────────
const PUSH_TOKEN = 'fcm-' + 'y'.repeat(60);   // synthetic
const memoryStorage = () => { const m = new Map(); return {getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; };

test('push: launch and resume sending the same token at once make one POST', async () => {
  pushTest.reset();
  let release;
  const posts = [];
  const slow = {post: (path, body) => { posts.push([path, body]); return new Promise((r) => { release = () => r({}); }); }};
  const storage = memoryStorage();
  const a = sendToken(slow, PUSH_TOKEN, storage, 'android');
  const b = sendToken(slow, PUSH_TOKEN, storage, 'android');        // while the first is on its way
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(posts.length, 1);
  release();
  assert.deepEqual(await Promise.all([a, b]), [true, true]);
  assert.equal(await sendToken(slow, PUSH_TOKEN, storage, 'android'), false);   // sent once per app start, as before
  assert.equal(posts.length, 1);
});

test('push: a failed send is not remembered, so the next call tries again', async () => {
  pushTest.reset();
  let calls = 0;
  const flaky = {post: async () => { calls += 1; if (calls === 1) throw new Error('offline'); return {}; }};
  await assert.rejects(sendToken(flaky, PUSH_TOKEN, memoryStorage(), 'android'));
  assert.equal(await sendToken(flaky, PUSH_TOKEN, memoryStorage(), 'android'), true);
  assert.equal(calls, 2);
});

// ── 6. DigiLocker: one clear button ─────────────────────────────────────────
const LINK = 'https://api.digitallocker.gov.in/x';
const dl = (session, more = {}) => ({enabled: true, consent_text: 'Consent text', consent_version: 'v3', session, ...more});
const primaries = (html) => html.split('class="primary"').length - 1;

test('digilocker: with a link, Continue is the only primary and Start again sits under "Link not working?"', () => {
  for (const session of [
    {id: 's1', state: 'awaiting_consent', unfinished: true, can_restart: true, consent_url: LINK},   // one-tap retry form
    {id: 's1', state: 'awaiting_consent', can_restart: true, consent_url: LINK},                     // checkbox form
    {id: 's1', state: 'awaiting_consent', can_request_photo: true, consent_url: LINK},
  ]) {
    const html = renderDigilocker(dl(session), safe);
    assert.equal(primaries(html), 1, JSON.stringify(session));
    assert.match(html, /id="digilocker-open" class="primary">Continue in DigiLocker/);
    const open = html.indexOf('id="digilocker-open"'), more = html.indexOf('<details class="dl-restart"><summary>Link not working?</summary>');
    assert.ok(open > 0 && more > open, 'Link not working? comes under Continue');
    assert.ok(html.indexOf('<form id="digilocker-start"') > more, 'the start form is inside it');
    assert.match(html, /class="secondary" type="submit">/);
  }
  const retry = renderDigilocker(dl({id: 's1', state: 'awaiting_consent', unfinished: true, can_restart: true, consent_url: LINK}), safe);
  assert.match(retry, /<form id="digilocker-start" data-retry="1"><button class="secondary" type="submit">Start again with a new link/);
  assert.match(retry, /repeats your agreement/);                         // the agreement repeat is unchanged
});

test('digilocker: without a link, the Create / Try again button stays the primary action (as before)', () => {
  const cases = [
    [null, 'Create DigiLocker link'],
    [{id: 's1', state: 'expired'}, 'Create DigiLocker link'],
    [{id: 's1', state: 'complete', can_request_photo: true}, 'Create a new document-sharing link'],
    [{id: 's1', state: 'unavailable', can_restart: true}, 'Try again'],
    [{id: 's1', state: 'not_confirmed', unfinished: true, can_restart: true}, 'Try again'],
  ];
  for (const [session, label] of cases) {
    const html = renderDigilocker(dl(session, {attempts_left: 3}), safe);
    assert.doesNotMatch(html, /digilocker-open|dl-restart|Link not working/, label);
    assert.match(html, new RegExp(`<button class="primary" type="submit">${label}</button>`), label);
    assert.equal(primaries(html), 1, label);
  }
  assert.match(renderDigilocker(dl({id: 's1', state: 'unavailable', can_restart: true}, {attempts_left: 3}), safe), /3 of 5 DigiLocker tries left today\./);
  const recovery = renderDigilocker(dl({id: 's1', state: 'outcome_unknown', recovery_required: true, consent_url: LINK}), safe);
  assert.doesNotMatch(recovery, /dl-restart/);                               // no form to tuck away: unchanged
  assert.match(recovery, /interrupted\. Your progress is saved/);
});

test('digilocker: the tucked-away form still submits; a render without any form binds without throwing', async () => {
  globalThis.crypto ??= (await import('node:crypto')).webcrypto;
  const calls = []; let submit;
  const form = {dataset: {retry: '1'}, elements: {}, addEventListener: (n, fn) => { if (n === 'submit') submit = fn; }};
  const root = {querySelector: (q) => (q === '#digilocker-start' ? form : null)};
  bindDigilocker(root, {session: {post: async (...a) => { calls.push(a); return {}; }}, run: (fn) => fn(), data: {consent_version: 'v3', session: {consent_url: LINK}}, patch: () => {}});
  await submit({preventDefault() {}});
  assert.equal(calls[0][1].consent, true);
  const empty = {querySelector: () => null};
  assert.doesNotThrow(() => bindDigilocker(empty, {session: {}, run: () => {}, data: {}, patch: () => {}}));
});

// Item 8: the stepper's "locked" note is kept in the screen data, so the background poll's re-render
// does not blank it (the flaky e2e/signup-steps.spec.js:65). Escaped like every other text.
test('verification stepper: the step note survives a re-render and is escaped', async () => {
  const {sequence} = await import('../src/screens/verification.js');
  const note = (html) => html.match(/<p class="hint" id="verify-step-note"[^>]*>([^<]*)<\/p>/)[1];
  assert.equal(note(sequence({}, safe)), '');
  assert.equal(note(sequence({_verifyStepNote: 'Live face check is locked. Opens after DigiLocker.'}, safe)),
    'Live face check is locked. Opens after DigiLocker.');
  assert.equal(note(sequence({_verifyStepNote: '<b>x</b>'}, safe)), '&lt;b&gt;x&lt;/b&gt;');
});
