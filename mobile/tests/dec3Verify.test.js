// dec3 batch (P0, 3 Dec): Verification ordering and the DigiLocker return.
//  - "Verified" too early: while the avatar is being made (or waiting for the member's pick) nothing
//    says Verified, the avatar step is not marked Done and there is no "Go to Home".
//  - DigiLocker: no manual "Retrieve my details" box; an unfinished session offers a one-tap Try again;
//    coming back without the return link still fetches the result once; details arriving show a skeleton.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, steps, holdsHome, settledVerified, load} from '../src/screens/verification.js';
import {render as renderDigilocker, bind as bindDigilocker, UNFINISHED} from '../src/digilocker.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const identity = {name: 'Test Member', age: 31, document_address: 'Addr'};
function member({avatar = 'accepted', verified = true, face = 'matched', results = []} = {}) {
  return {enabled: true, environment: 'preproduction', verified, verified_at: verified ? 1796000000 : null,
    bundle: {enabled: true, consented: true, pan_state: 'received', employment_identifier_available: true},
    digilocker: {enabled: true, session: {id: 's1', state: 'complete', identity}}, payment: {required: true, can_begin: true, state: 'paid'},
    face: {operation: 'liveness_secure', state: face}, avatar: {state: avatar}, results,
    status: {verified, checks: [], checks_done: verified, checks_running: false, final_approval: {enabled: false, approved: verified}}};
}

test('the avatar being made holds Home and never says Verified', () => {
  for (const state of ['queued', 'submitting', 'ready']) {
    const data = member({avatar: state});
    assert.equal(holdsHome(data), true, state);
    assert.equal(settledVerified(data), false, state);
    const html = render({data, safe});
    assert.doesNotMatch(html, /You are verified/, state);
    assert.doesNotMatch(html, /id="verify-go-home"/, state);
    assert.match(html, /Finish your avatar first; Home opens right after/, state);
    assert.notEqual(steps(data).find((x) => x.key === 'avatar').status, 'done', state);
  }
  const staged = member({avatar: 'draft'}); staged.avatar._stagedSelfie = 'data:image/png;base64,AAAA';
  assert.equal(holdsHome(staged), true);
});

test('a new avatar being made from Settings never takes Verified away', () => {
  for (const state of ['queued', 'submitting', 'ready']) {
    const data = member({avatar: state}); data.avatar.regenerating = true;
    assert.equal(holdsHome(data), false, state);
    assert.equal(settledVerified(data), true, state);
  }
});

test('after the avatar is accepted: Verified once, with one Go to Home', () => {
  const data = member({avatar: 'accepted'});
  assert.equal(holdsHome(data), false);
  assert.equal(settledVerified(data), true);
  const html = render({data, safe});
  // dec3 phone fixes (owner, 3 Dec; deliberately changed): "Verified" + "You are verified" was a duplicate. Verified
  // shows ONCE as the header's green chip, with what it means; no "You are verified" sentence anywhere.
  assert.equal(html.split('verify-verified-chip').length - 1, 1);
  assert.match(html, /Your matches can see that you are a real, checked member\./);
  assert.doesNotMatch(html, /You are verified/);
  assert.equal(html.split('real, checked member').length - 1, 1);
  assert.equal(html.split('id="verify-go-home"').length - 1, 1);
  assert.ok(steps(data).every((x) => x.status === 'done'));
});

test('background checks running never hold the member back (no extra jump)', () => {
  const data = member({avatar: 'accepted', results: [{operation: 'fir_search', state: 'processing'}]});
  assert.equal(holdsHome(data), false);
});

test('face or DigiLocker work in progress also holds Home', () => {
  assert.equal(holdsHome(member({face: 'retrieving', avatar: 'not_started'})), true);
  const dl = member({avatar: 'not_started'}); dl.digilocker.session = {id: 's1', state: 'retrieving'};
  assert.equal(holdsHome(dl), true);
  dl.digilocker.session.recovery_required = true;                 // stuck with our team: not the member's wait
  assert.equal(holdsHome(dl), false);
});

test('an unfinished DigiLocker session: calm line and one-tap Try again (no checkbox)', () => {
  const html = renderDigilocker({enabled: true, consent_text: 'Consent text', attempts_left: 4, daily_link_limit: 5,
    session: {id: 's1', state: 'not_confirmed', unfinished: true, can_restart: true, message: UNFINISHED, error_code: 'session_incomplete'}}, safe);
  assert.ok(html.includes("DigiLocker wasn&#39;t finished") || html.includes(UNFINISHED.replaceAll('&', '&amp;')));
  assert.match(html, /<form id="digilocker-start" data-retry="1">/);
  assert.match(html, />Try again</);
  assert.doesNotMatch(html, /type="checkbox"/);
  assert.match(html, /repeats your agreement/);
  assert.doesNotMatch(html, /digilocker-complete|Retrieve my details/);
});

test('a link left open: Continue in DigiLocker, and a quiet Start again', () => {
  const html = renderDigilocker({enabled: true, consent_text: 'Consent', session: {id: 's1', state: 'awaiting_consent', attempts: 0, unfinished: true, can_restart: true,
    consent_url: 'https://api.digitallocker.gov.in/x'}}, safe);
  assert.match(html, /id="digilocker-open" class="primary">Continue in DigiLocker/);
  assert.match(html, /class="secondary" type="submit">Start again with a new link/);
  assert.equal(html.split('class="primary"').length - 1, 1);       // one primary action
});

test('details on their way: a skeleton, never a spinner', () => {
  const html = renderDigilocker({enabled: true, session: {id: 's1', state: 'retrieving'}}, safe);
  assert.match(html, /dl-receiving/);
  assert.match(html, /Getting your details from DigiLocker/);
  assert.match(html, /class="sk sk-line"/);
  assert.doesNotMatch(html, /spinner/);
});

test('Try again sends a fresh session with the same agreement', async () => {
  const calls = []; let submit;
  const form = {dataset: {retry: '1'}, elements: {}, addEventListener: (n, fn) => { if (n === 'submit') submit = fn; }};
  const root = {querySelector: (q) => (q === '#digilocker-start' ? form : null)};
  globalThis.crypto ??= (await import('node:crypto')).webcrypto;
  bindDigilocker(root, {session: {post: async (...a) => { calls.push(a); return {}; }}, run: (fn) => fn(), data: {consent_version: 'digilocker-screening-v3'}, patch: () => {}});
  await submit({preventDefault() {}});
  await Promise.resolve();
  assert.equal(calls[0][0], '/api/v1/verification/digilocker/sessions');
  assert.equal(calls[0][1].consent, true);
  assert.equal(calls[0][1].consent_version, 'digilocker-screening-v3');
});

test('back in the app without the return link: the opened link is fetched once', async () => {
  const store = new Map([['dhashu.digilockerOpened', 's1']]);
  globalThis.localStorage = {getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k)};
  const posts = [];
  const session = {
    get: async (path) => {
      if (path === '/api/v1/verification/digilocker') return {enabled: true, session: {id: 's1', state: 'awaiting_consent', consent_url: 'https://api.digitallocker.gov.in/x'}};
      if (path === '/api/v1/verification/summary') return {checks: {}, digilocker: {enabled: true, session: {id: 's1', state: 'complete', identity}}};
      throw Object.assign(new Error('x'), {status: 404});
    },
    post: async (...a) => { posts.push(a); return {}; },
  };
  const data = await load(session);
  assert.deepEqual(posts, [['/api/v1/verification/digilocker/sessions/s1/complete', {consent_completed: true}]]);
  assert.equal(store.has('dhashu.digilockerOpened'), false);          // handled once
  assert.equal(data._returnedFrom, 'digilocker');
  await load(session);
  assert.equal(posts.length, 1);                                      // never a second retrieval
  delete globalThis.localStorage;
});
