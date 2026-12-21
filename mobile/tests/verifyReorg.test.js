// verify-screen-reorg: the Verification screen is reorganised only (nothing removed). These tests cover the new
// layout: the Background checks roll-up, its agreement with the stepper, where the age alert and the document
// rows live, which step cards render and which are open, the ids bind() needs, and how many cards a state shows.
// No network, timers, files or sockets are opened, so there is nothing to close (Windows holds open handles).
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, steps, rollUp, ROLLUP_LABEL, bind} from '../src/screens/verification.js';
import {states, checks} from './fixtures/verifyStates.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const html = (data) => render({data, safe});
const opening = (h, attr) => h.match(new RegExp(`<[a-z]+[^>]*${attr}[^>]*>`))?.[0] ?? null;
const checklistOf = (h) => h.slice(h.indexOf('aria-label="Verification checklist"'), h.indexOf('</section>', h.indexOf('aria-label="Verification checklist"')));
const isOpen = (tag) => / open(?=[\s>])/.test(tag);
const LABEL_TO_STATUS = Object.fromEntries(Object.entries(ROLLUP_LABEL).map(([k, v]) => [v, k]));
// the roll-up as the member reads it: the badge in the title of the Background checks fold
function rollupOf(h) {
  const summary = h.slice(h.indexOf('id="verification-checks"')).match(/<summary[\s\S]*?<\/summary>/)[0];
  const label = [...summary.matchAll(/<\/i>([^<]+)<\/span>/g)].pop()[1];
  assert.ok(label in LABEL_TO_STATUS, `unknown roll-up label ${label}`);
  return LABEL_TO_STATUS[label];
}
// direct children of the screen root, with their class names (the generated markup is well formed)
function topLevel(h) {
  const out = [], stack = [], VOID = new Set(['input', 'br', 'img', 'hr', 'meta', 'link']);
  for (const m of h.matchAll(/<(\/?)([a-zA-Z0-9]+)([^>]*?)(\/?)>/g)) {
    const [, close, tag, attrs, self] = m;
    if (close) { stack.pop(); continue; }
    if (stack.length === 1) out.push({tag, cls: (attrs.match(/class="([^"]*)"/)?.[1] ?? '').split(/\s+/), attrs});
    if (!VOID.has(tag) && !self) stack.push(tag);
  }
  return out;
}
const cards = (h) => topLevel(h).filter((e) => e.cls.includes('card') || e.cls.includes('verify-group'));

// ---- 1. roll-up: worst state wins ----
// An independent statement of the rule (rank, highest wins) to compare the implementation against.
const RANK = {attention: 5, working: 4, team: 3, locked: 2, done: 1};
const SERVER = {done: 'done', working: 'running', team: 'team', locked: 'waiting', attention: 'attention'};   // row status -> the server's check state
const STATES = Object.keys(RANK);

test('roll-up: every court / FIR / employment combination gives the worst state (table driven)', () => {
  let n = 0;
  for (const court of STATES) for (const fir of STATES) for (const emp of STATES) {
    const expected = [court, fir, emp].reduce((a, b) => (RANK[b] > RANK[a] ? b : a));
    assert.equal(rollUp([{status: court}, {status: fir}, {status: emp}]), expected, `${court}/${fir}/${emp}`);
    const data = {...states.checksRunning, status: checks(SERVER[court], SERVER[fir], SERVER[emp])};
    const h = html(data);
    assert.equal(rollupOf(h), expected, `rendered ${court}/${fir}/${emp}`);
    assert.match(h.slice(h.indexOf('id="verification-checks"'), h.indexOf('</summary>', h.indexOf('id="verification-checks"'))), new RegExp(`>${ROLLUP_LABEL[expected]}<`));
    n += 1;
  }
  assert.equal(n, 125);
});

test('roll-up: the labels are the brief\'s, and the shared STATUS label for working is untouched', () => {
  assert.deepEqual(ROLLUP_LABEL, {attention: 'Needs attention', working: 'In progress', team: 'Waiting for our team', locked: 'Not started', done: 'Done'});
  const running = html({...states.checksRunning});
  assert.equal(rollupOf(running), 'working');
  assert.match(running.slice(running.indexOf('id="verification-checks"')), />In progress</);
  assert.match(running.slice(running.indexOf('verify-steps'), running.indexOf('verify-step-final')), /Working…/);   // the stepper still says Working…
});

test('roll-up: a check the owner turned Off is hidden and excluded; an optional check never holds it back unless it needs attention', () => {
  const only = (list) => ({...states.checksRunning, status: {verified: false, checks_done: false, checks_running: false, checks: list}});
  // FIR and employment are Off (not in status): only the court row counts and shows
  const off = html(only([{check: 'court', state: 'done', optional: false}]));
  assert.doesNotMatch(checklistOf(off), /FIR check|Employment record/);
  assert.match(checklistOf(off), /Criminal court/);
  assert.equal(rollupOf(off), 'done');
  // an optional check that is still working or waiting is excluded ...
  assert.equal(rollupOf(html(only([{check: 'court', state: 'done'}, {check: 'fir', state: 'done'}, {check: 'employment', state: 'running', optional: true}]))), 'done');
  assert.equal(rollupOf(html(only([{check: 'court', state: 'done'}, {check: 'fir', state: 'done'}, {check: 'employment', state: 'team', optional: true}]))), 'done');
  // ... unless it needs attention
  assert.equal(rollupOf(html(only([{check: 'court', state: 'done'}, {check: 'fir', state: 'done'}, {check: 'employment', state: 'attention', optional: true}]))), 'attention');
  // a required check still counts when an optional one is done
  assert.equal(rollupOf(html(only([{check: 'court', state: 'running'}, {check: 'employment', state: 'done', optional: true}]))), 'working');
  // the "DigiLocker details match" row counts when its rule is on, and is excluded when it is optional
  assert.equal(rollupOf(html(only([{check: 'court', state: 'done'}, {check: 'documents', state: 'team'}]))), 'team');
  assert.equal(rollupOf(html(only([{check: 'court', state: 'done'}, {check: 'documents', state: 'team', optional: true}]))), 'done');
  assert.equal(rollUp([]), 'done');
});

test('Your steps is closed initially and preserves the open state across refreshes',()=>{
 const id='id="verification-steps"';
 assert.equal(isOpen(opening(html(states.fresh),id)),false);
 assert.equal(isOpen(opening(html({...states.midFlow,_verificationFolds:['verification-steps']}),id)),true);
 assert.equal(isOpen(opening(html({...states.midFlow,_verificationFolds:[]}),id)),false);
});

test('roll-up: the fold is closed by default and open when a check needs attention; a member\'s choice is kept', () => {
  assert.equal(isOpen(opening(html(states.checksRunning), 'id="verification-checks"')), false);
  assert.equal(isOpen(opening(html(states.needsAttention), 'id="verification-checks"')), true);
  assert.equal(isOpen(opening(html({...states.needsAttention, _verificationFolds: []}), 'id="verification-checks"')), false);   // the member closed it
  assert.equal(isOpen(opening(html({...states.checksRunning, _verificationFolds: ['verification-checks']}), 'id="verification-checks"')), true);
  assert.match(opening(html(states.fresh), 'id="verification-checks"'), /class="card verification-fold has-chevron"/);
});

// ---- 2. the roll-up never contradicts the stepper's Background checks step ----
test('roll-up agrees with the stepper step for the same data (125 server combinations and every fixture)', () => {
  const stepOf = (data) => steps(data).find((x) => x.key === 'checks').status;
  const seen = new Set();
  const check = (data, label, [court, fir, emp] = []) => {
    const step = stepOf(data), roll = rollupOf(html(data));
    seen.add(`${step}/${roll}`);
    assert.equal(step === 'done', roll === 'done', `${label}: step ${step}, roll-up ${roll}`);           // never Done on one side only
    assert.equal(step === 'attention', roll === 'attention', `${label}: step ${step}, roll-up ${roll}`);
    if (step === 'working') assert.equal(roll, 'working', label);
    if (step === 'locked') assert.equal(roll, 'locked', label);
    // Not a contradiction, but the one place the two wordings differ: nothing running, nothing needs the member, and a
    // check is not created yet (server state "waiting"), with no check waiting for our team. The stepper falls through to
    // "Waiting for our team"; the roll-up follows the brief's table and says "Not started". Pinned here so a change is deliberate.
    if (step === 'team') assert.equal(roll, [court, fir, emp].includes('team') ? 'team' : 'locked', label);
  };
  for (const court of Object.values(SERVER)) for (const fir of Object.values(SERVER)) for (const emp of Object.values(SERVER))
    check({...states.checksRunning, status: checks(court, fir, emp)}, `${court}/${fir}/${emp}`, [court, fir, emp]);
  for (const [name, data] of Object.entries(states)) check(data, name);
  // the legacy path: no server status part, results only
  check({...states.checksRunning, status: undefined}, 'legacy running');
  check({...states.verified, status: undefined, verified: false}, 'legacy done');
  assert.ok(seen.has('done/done') && seen.has('attention/attention') && seen.has('working/working') && seen.has('team/team') && seen.has('locked/locked'), [...seen].join(' '));
});

// ---- 3. the age difference is visible outside the fold; Name and Document address are inside it ----
test('age mismatch: the alert is on the main screen, Name, Age and Document address are inside "View document details"', () => {
  const h = html({...states.midFlow, bundle: {...states.midFlow.bundle, declared_age: 34}});
  const fold = h.indexOf('id="verification-details"'), foldEnd = h.indexOf('</details>', fold);
  const alert = h.indexOf('Your profile age is different. Our team will check it with you.');
  assert.ok(alert > -1 && (alert < fold || alert > foldEnd), 'the alert must be outside the fold');
  assert.equal(h.split('Your profile age is different.').length - 1, 1);                               // said once, not twice
  assert.match(h.slice(h.lastIndexOf('<div class="verify-age-alert"', alert), alert), /data-icon="warning"[\s\S]*Needs attention/);
  const inside = h.slice(fold, foldEnd);
  for (const label of ['Name', 'Age', 'Document address']) assert.match(inside, new RegExp(`class="bgv-label">${label}<`), label);
  assert.match(inside, /profile says 34/);
  // no mismatch: no alert at all
  assert.doesNotMatch(html(states.midFlow), /verify-age-alert|Your profile age is different/);
  // the identity rows are no longer a separate block on the main screen
  assert.doesNotMatch(h, /verify-subhead|>Identity</);
});

// ---- 4. only the current step is open; done steps are collapsed; locked steps have no card ----
test('step cards: locked render none, done render collapsed, the current step renders open', () => {
  const fresh = html(states.fresh);
  assert.ok(opening(fresh, 'data-step-card="payment"'), 'the current step has a card');
  for (const key of ['digilocker', 'face', 'avatar']) assert.equal(opening(fresh, `data-step-card="${key}"`), null, `${key} is locked: no card`);
  assert.doesNotMatch(fresh, /id="verification-face"|id="verification-avatar"/);
  assert.match(fresh.slice(fresh.indexOf('verify-steps'), fresh.indexOf('verify-step-final')), /Opens after the payment\./);   // the stepper says why
  const mid = html(states.midFlow);
  for (const key of ['payment', 'digilocker']) {
    const tag = opening(mid, `data-step-card="${key}"`);
    assert.match(tag, /<details /); assert.equal(isOpen(tag), false, `${key} is done: collapsed`);
  }
  assert.equal(isOpen(opening(mid, 'id="verification-face"')), true);                                  // the current step
  assert.equal(opening(mid, 'data-step-card="avatar"'), null);                                         // locked until the face check
  // each collapsed step keeps its one-line summary: title, Done badge and chevron
  assert.match(mid, /<summary[^>]*><span class="verify-fold-title">Payment<span[^>]*>, <\/span><\/span><span class="bgv-badge good"><i class="icon-slot" data-icon="check" aria-hidden="true"><\/i>Done<\/span><span class="verify-chevron" aria-hidden="true"><i class="icon-slot" data-icon="expand"/);
  // when the avatar is current, the face check is a collapsed fold
  const avatarTurn = html({...states.midFlow, face: {enabled: true, operation: 'liveness_secure', state: 'matched'}, avatar: {enabled: true, state: 'not_started', can_capture: true, options: []}});
  assert.equal(isOpen(opening(avatarTurn, 'id="verification-face"')), false);
  assert.equal(isOpen(opening(avatarTurn, 'id="verification-avatar"')), true);
  // a member's own choice survives the re-render
  assert.equal(isOpen(opening(html({...states.midFlow, _verificationFolds: ['verification-payment']}), 'data-step-card="payment"')), true);
  assert.equal(isOpen(opening(html({...states.midFlow, _verificationFolds: []}), 'id="verification-face"')), false);
});

test('step cards: one primary button on the whole screen, in every state', () => {
  for (const [name, data] of Object.entries(states)) assert.ok((html(data).match(/class="[^"]*\bprimary\b[^"]*"/g) || []).length <= 1, name);
});

// ---- 5. the ids and attributes bind() and the keep-view logic rely on ----
test('ids: the ids bind() uses exist wherever their element is shown (fresh account and mid-flow)', () => {
  const has = (h, id) => h.includes(`id="${id}"`);
  const fresh = html(states.fresh), mid = html(states.midFlow), running = html(states.checksRunning), done = html(states.verified);
  // always present
  for (const h of [fresh, mid, running, done]) for (const id of ['verify-live', 'verify-step-note', 'verification-checks', 'verification-details']) assert.ok(has(h, id), id);
  assert.ok(has(fresh, 'verification-pay-start') || has(fresh, 'verification-pay') || /data-step-card="payment"/.test(fresh));
  // shown when their step is not locked
  for (const id of ['verification-face']) assert.ok(has(mid, id) && has(running, id), id);
  for (const id of ['verification-avatar', 'verification-avatar-body']) assert.ok(has(running, id) && has(done, id), id);
  assert.ok(has(done, 'verify-go-home'));
  assert.ok(has(html({...states.midFlow, results: [{operation: 'fir_result', environment: 'preproduction', state: 'needs_review'}]}), 'bgv-refresh'));
  assert.ok(has(html({...states.midFlow, bundle: {...states.midFlow.bundle, consented: false}}), 'bgv-bundle-form'));
  assert.ok(has(html({...states.midFlow, bundle: {...states.midFlow.bundle, pan_retry_available: true}}), 'digilocker-pan-retry'));
  assert.ok(has(html({...states.midFlow, bundle: {...states.midFlow.bundle, pan_retry_available: true}}), 'digilocker-pan-missing'));
  // every step card keeps its data-step-card when it has a card
  for (const key of ['payment', 'digilocker', 'face', 'checks', 'verified']) assert.ok(opening(mid, `data-step-card="${key}"`), key);
  for (const key of ['payment', 'digilocker', 'face', 'avatar', 'checks', 'verified']) assert.ok(opening(running, `data-step-card="${key}"`), key);
  // keep-view anchors and the live regions
  for (const h of [fresh, mid, running]) { assert.match(h, /data-keep="here"/); assert.match(h, /data-keep="row-Criminal court"/); assert.match(h, /id="verify-live"[^>]*aria-live="polite"/); assert.match(h, /id="verify-step-note"[^>]*aria-live="polite"/); assert.match(h, /aria-label="Verification checklist" aria-live="polite"/); }
  // the stepper still has its five buttons, for locked steps too
  assert.equal((fresh.match(/data-step-go="/g) || []).length, 5);
});

test('bind: a missing card (a locked step) is fine, and a step that becomes current is opened once, a finished one closed', () => {
  const folds = {};
  const fold = (key, open, cls) => ({open, classList: {contains: (c) => c === cls}, tagName: 'DETAILS', key});
  const root = {querySelector: (sel) => folds[sel.match(/data-step-card="(\w+)"/)?.[1]] ?? null, querySelectorAll: () => []};
  const ctx = (data) => ({session: {}, run: () => {}, patch: () => {}, data});
  const avatar = {...states.midFlow, face: {enabled: true, operation: 'liveness_secure', state: 'matched'}, avatar: {enabled: true, state: 'not_started', can_capture: true, options: []}};
  assert.doesNotThrow(() => bind({querySelector: () => null, querySelectorAll: () => []}, ctx(states.fresh)));   // no cards at all
  bind(root, ctx(states.midFlow));                                                                           // the face check is current
  folds.face = fold('face', false, 'card'); folds.avatar = null;
  bind(root, ctx({...states.midFlow, _poll: 1}));                                                            // same step: nothing is touched
  assert.equal(folds.face.open, false);
  folds.face = fold('face', true, 'verify-done'); folds.avatar = fold('avatar', false, 'card');
  bind(root, ctx(avatar));                                                                                   // the avatar is current now
  assert.equal(folds.avatar.open, true);
  assert.equal(folds.face.open, false);
});

// ---- 6. how many cards each state shows (the 375 px browser spec checks the same states visibly) ----
test('layout: a state shows at most 5 top-level cards', () => {
  for (const [name, data] of Object.entries(states)) {
    const found = cards(html(data));
    assert.ok(found.length <= 5, `${name}: ${found.length} cards (${found.map((c) => c.cls.join('.')).join(' | ')})`);
  }
  // the header and the stepper are one group, and the done steps share one card
  const h = html(states.checksRunning);
  assert.equal((h.match(/class="verify-group"/g) || []).length, 1);
  assert.equal((h.match(/class="card verify-done-group"/g) || []).length, 1);
  assert.ok(h.indexOf('class="verify-group"') < h.indexOf('verify-done-group') && h.indexOf('verify-done-group') < h.indexOf('id="verification-checks"'));
});

// ---- nothing removed: every distinct sentence is still on the screen, once ----
test('hints: every distinct sentence is kept once, in one closed fold', () => {
  for (const identity of [true, false]) {
    const h = html(identity ? states.midFlow : states.fresh);
    const fold = h.slice(h.indexOf('id="verification-hints"'), h.indexOf('</details>', h.indexOf('id="verification-hints"')));
    assert.equal(isOpen(opening(h, 'id="verification-hints"')), false);
    assert.match(fold, /How to read these results/);
    const sentences = identity
      ? ['Your name and age have been updated from DigiLocker.', 'Age is calculated from your Aadhaar date of birth, which we keep private.']
      : ['Your name and age will update automatically from confirmed DigiLocker details.'];
    for (const s of [...sentences, 'Your name is revealed later in the matching journey.',
      'Each check has its own result.', 'A completed search with no records means that search returned nothing; it is not a full criminal clearance.'])
      assert.equal(h.split(s).length - 1, 1, s);
    // The employment sentence shows only while the server has employment screening on (midFlow models that; fresh does not).
    assert.equal(h.split('An earlier employment record does not confirm where you work now.').length - 1, identity ? 1 : 0);
  }
  assert.doesNotMatch(html(states.midFlow), /contract/i);
});
