// bgv-results 6b / 6c / "Scroll jump": the in-place keep-view helper, the Verification live line,
// the 5-second poll that only runs while something is running, the return deep links and the
// once-only return handling. No provider is called; fakes stand in for the DOM and Capacitor.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as keepView from '../src/ui/keepView.js';
import {liveLine, schedulePoll, steps, render, load} from '../src/screens/verification.js';
import * as deepLinks from '../src/ui/deepLinks.js';
import {completeOnReturn} from '../src/faceMatch.js';

// ---- a tiny fake DOM: elements with tag, id, dataset, open, a box and children ----
function node(tag, {id = '', data = {}, open, top = 0, height = 40, summary, children = []} = {}) {
  const el = {tagName: tag, id, dataset: data, open, children, box: {top, height},
    getBoundingClientRect() { return {top: this.box.top, bottom: this.box.top + this.box.height, height: this.box.height}; },
    querySelector(sel) { return sel === 'summary' && summary ? {textContent: summary} : null; }};
  return el;
}
function root(nodes) {
  const all = () => nodes;
  return {querySelectorAll(sel) {
    if (sel === 'details') return all().filter((n) => n.tagName === 'DETAILS');
    return all();                                   // the anchor list: every element, in order
  }};
}
function win(y = 0) { return {scrollY: y, moves: [], scrollTo(x, to) { this.moves.push(to); this.scrollY = to; }}; }

test('keepView: open sections and the reading position survive a full re-render', () => {
  const before = root([node('SECTION', {data: {stepCard: 'payment'}, top: -900}), node('DETAILS', {id: 'verification-face', open: true, top: -300}),
    node('DETAILS', {summary: 'View document details', open: true, top: 120}), node('H2', {top: 400})]);
  const w = win(2700);
  const snap = keepView.snapshot(before, w);
  assert.equal(snap.anchor.key, 'details:View document details');   // the first element still on screen (face is above it)
  // The fresh render: both sections closed (the 2 Dec bug) and the content above grew by 60 px.
  const face = node('DETAILS', {id: 'verification-face', open: false, top: -240});
  const doc = node('DETAILS', {summary: 'View document details', open: false, top: 180});
  const after = root([node('SECTION', {data: {stepCard: 'payment'}, top: -840}), face, doc, node('H2', {top: 460})]);
  keepView.restore(after, snap, w);
  assert.equal(face.open, true); assert.equal(doc.open, true);     // nothing closed by itself
  assert.deepEqual(w.moves, [2760]);                                 // the anchor is back where it was
});

test('keepView: no change means no scroll at all; a missing anchor keeps scrollY', () => {
  const make = () => root([node('DETAILS', {id: 'a', open: false, top: 50})]);
  const w = win(500);
  const snap = keepView.snapshot(make(), w);
  keepView.restore(make(), snap, w);
  assert.deepEqual(w.moves, []);
  const w2 = win(500);
  const snap2 = keepView.snapshot(root([node('DIV', {id: 'gone', top: 10})]), w2);
  w2.scrollY = 0;                                                    // the browser clamped it
  keepView.restore(root([]), snap2, w2);
  assert.deepEqual(w2.moves, [500]);
  assert.equal(keepView.restore(null, snap2, w2), false);
});

test('live line says what is happening now, and the cancel sentence after a DigiLocker cancel', () => {
  assert.equal(liveLine({digilocker: {session: {state: 'retrieving'}}}), 'Receiving your Aadhaar details…');
  assert.equal(liveLine({face: {state: 'retrieving'}}), 'Matching your face with Aadhaar…');
  assert.equal(liveLine({_returning: 'digilocker'}), 'Receiving your details…');
  assert.equal(liveLine({_returnedFrom: 'digilocker', digilocker: {session: {state: 'not_confirmed'}}}), 'You cancelled DigiLocker. Try again when ready.');
  assert.equal(liveLine({results: [{operation: 'individual_search', state: 'result_available'}, {operation: 'fir_result', state: 'verified'}]}),
    'Court record check: searching… · FIR check: done');
  assert.equal(liveLine({results: [{operation: 'fir_result', state: 'verified'}]}), '');   // nothing running: no line
});

test('poll every 5 s only while something runs and the app is visible', () => {
  const timers = []; const fired = [];
  const w = {document: {hidden: false}, setTimeout(fn, ms) { timers.push([fn, ms]); return timers.length; }, clearTimeout() {}, dispatchEvent(e) { fired.push(e.type); }};
  assert.equal(schedulePoll({face: {state: 'retrieving'}}, w), true);
  assert.equal(timers[0][1], 5000);
  timers[0][0](); assert.deepEqual(fired, ['dhashu:verify-poll']);
  assert.equal(schedulePoll({face: {state: 'matched'}}, w), false);                         // idle: stops
  assert.equal(schedulePoll({face: {state: 'retrieving'}}, {...w, document: {hidden: true}}), false);   // battery
});

test('DigiLocker shows the minimum age without retry or cooldown instructions', () => {
  const message='You must be 18 or older to use DhaShu.';
  const data={digilocker:{enabled:true,member_state:'team',user_message:message,attempts_left:3,
    session:{state:'needs_review',error_code:'underage',cooling_down:true,cooldown_until:'2026-12-01T12:00:00Z'}}};
  assert.equal(steps(data).find(step=>step.key==='digilocker').text,message);
  const html=render({data,safe:String});
  assert.match(html,/role="alert">You must be 18 or older/);
  assert.doesNotMatch(html,/DigiLocker tries left|Cooldown ends|id="digilocker-start"/);
});

test('stepper: one "Your turn", Working while a partner works, Waiting for our team, Not started', () => {
  const data = {payment: {required: true, can_begin: true}, digilocker: {session: {identity: {age: 30}}}, bundle: {consented: true},
    face: {operation: 'liveness_secure', state: 'matched'}, avatar: {state: 'not_started'},
    results: [{operation: 'current_employer', state: 'not_confirmed'}, {operation: 'individual_result', state: 'outcome_unknown'}, {operation: 'fir_result', state: 'verified'}]};
  const s = Object.fromEntries(steps(data).map((x) => [x.key, x.status]));
  assert.deepEqual(s, {payment: 'done', digilocker: 'done', face: 'done', avatar: 'turn', checks: 'team'});
  const html = render({data, safe: (v) => String(v ?? '')});
  assert.equal((html.match(/class="primary"/g) || []).length <= 1, true);    // one primary button on the screen
  assert.match(html, /3 of 5 done/);
  assert.doesNotMatch(html, /summary:before|>\+</);
  // verify-screen-reorg: the one "Your turn" step (the avatar) is the open card; the finished face check is a collapsed fold
  assert.match(html, /<details class="verification-fold has-chevron" id="verification-avatar" data-step-card="avatar" open>/);
  assert.match(html, /<details class="verification-fold has-chevron verify-done" id="verification-face" data-step-card="face" >/);
});

test('deep links: back from the live face check and from DigiLocker', () => {
  assert.deepEqual(deepLinks.parse('dhashu://verify/face'), {kind: 'face-return'});
  assert.deepEqual(deepLinks.parse('dhashu://verify/digilocker'), {kind: 'digilocker-return'});
  assert.equal(deepLinks.decide({kind: 'face-return'}, true), 'return');
  assert.equal(deepLinks.decide({kind: 'face-return'}, false), 'defer');
  assert.notEqual(deepLinks.parse('dhashu://verify/faces')?.kind, 'face-return');   // only the exact shape
});

test('back from the face check: the result is fetched once, and only for an open capture', async () => {
  const calls = [];
  const session = {post: async (p, b) => { calls.push([p, b]); return {state: 'matched'}; }, get: async () => ({state: 'matched'})};
  assert.equal(await completeOnReturn(session, {operation: 'liveness_secure', session_id: 'f1', can_complete: true, state: 'awaiting_capture'}, async () => {}), true);
  assert.deepEqual(calls, [['/api/v1/profile/liveness/complete', {session_id: 'f1'}]]);
  assert.equal(await completeOnReturn(session, {operation: 'liveness_secure', session_id: 'f1', can_complete: false, state: 'matched'}), false);
  assert.equal(await completeOnReturn(session, {operation: 'liveness_secure', session_id: 'f1', can_complete: true, state: 'retrieving'}), false);
  assert.equal(calls.length, 1);
  // load(params.faceReturn) runs the same once-only completion and marks where the member came from.
  const seen = [];
  const s2 = {get: async (p) => { seen.push(p); if (p.endsWith('/liveness')) return {operation: 'liveness_secure', session_id: 'f2', can_complete: true, state: 'awaiting_capture'}; return {}; },
    post: async (p) => { seen.push('POST ' + p); return {state: 'matched'}; }};
  const data = await load(s2, {faceReturn: true});
  assert.ok(seen.includes('POST /api/v1/profile/liveness/complete'));
  assert.equal(data._returnedFrom, 'face');
});

// quick-fixes bugs 5 + 6 (owner, 2 Dec): a VERIFIED member (court + FIR verified, journey Dating) saw "Final
// approval: waiting for our team" and "Background checks: Working…". The server's status part is the one source.
test('verified member with leftover rows: every step Done, Approved with the IST date, nothing Working or Waiting', () => {
  // employment screening switched on (server flag), so the reviewed employment row is part of this screen.
  const data = {employment_check_enabled: true, enabled: true, environment: 'preproduction', payment: {required: true, can_begin: true}, bundle: {consented: true},
    digilocker: {session: {identity: {name: 'T', age: 30}}}, face: {operation: 'liveness_secure', state: 'matched'}, avatar: {state: 'accepted'},
    results: [{operation: 'individual_search', environment: 'preproduction', state: 'result_available'},      // finished search, still "result_available"
              {operation: 'individual_result', environment: 'preproduction', state: 'verified'},
              {operation: 'fir_search', environment: 'preproduction', state: 'result_available'},
              {operation: 'fir_result', environment: 'preproduction', state: 'verified'},
              {operation: 'current_employer', environment: 'preproduction', state: 'not_confirmed'}],       // satisfied by the owner's review
    status: {verified: true, verified_at: '2026-12-02T06:05:31Z', checks_done: true, checks_running: false,
             checks: [{check: 'court', state: 'done'}, {check: 'fir', state: 'done'}, {check: 'employment', state: 'done', reviewed: true}, {check: 'documents', state: 'done', required: false}]},
    verified: true, verified_at: '2026-12-02T06:05:31Z'};
  assert.deepEqual(steps(data).map((x) => x.status), ['done', 'done', 'done', 'done', 'done']);
  const html = render({data, safe: (v) => String(v ?? '')});
  assert.match(html, /Approved on 2 Dec 2026, 11:35 am/);
  const flow = html.slice(html.indexOf('verify-stepper'));
  assert.doesNotMatch(flow, /Working…|Waiting for our team/);
  assert.match(html, /Reviewed by our team\./);                                          // the employment review shows as Done
});

test('not verified: Working only while a result is really in flight', () => {
  const base = {enabled: true, payment: {required: true, can_begin: true}, bundle: {consented: true}, digilocker: {session: {identity: {age: 30}}},
    face: {operation: 'liveness_secure', state: 'matched'}, avatar: {state: 'accepted'}, results: [{operation: 'individual_search', state: 'result_available'}]};
  const team = {...base, status: {verified: false, checks_done: false, checks_running: false, checks: [{check: 'court', state: 'team'}, {check: 'fir', state: 'team'}, {check: 'employment', state: 'team'}]}};
  assert.equal(steps(team).find((x) => x.key === 'checks').status, 'team');            // a finished search is not "Working"
  const busy = {...base, status: {verified: false, checks_done: false, checks_running: true, checks: [{check: 'court', state: 'running'}]}};
  assert.equal(steps(busy).find((x) => x.key === 'checks').status, 'working');
});

// quick-fixes item 15: the Background checks shown come from the owner's Verification rules (status part).
test('rules: an Off check is hidden, an optional one never delays, final approval waits for backend readiness', () => {
  const data = {enabled: true, environment: 'preproduction', payment: {required: true, can_begin: true}, bundle: {consented: true},
    digilocker: {session: {identity: {name: 'T', age: 30}}}, face: {operation: 'liveness_secure', state: 'matched'}, avatar: {state: 'accepted'},
    results: [{operation: 'individual_result', environment: 'preproduction', state: 'verified'}],
    status: {verified: false, checks_done: true, checks_running: false, final_approval: {enabled: true, approved: false},
      checks: [{check: 'court', state: 'done', requirement: 'required', optional: false},
               {check: 'employment', state: 'team', requirement: 'optional', optional: true},
               {check: 'documents', state: 'team', requirement: 'optional', optional: true}]}};   // FIR is Off: not in status
  const html = render({data, safe: (v) => String(v ?? '')});
  assert.doesNotMatch(html, /FIR check/);
  assert.match(html, /Criminal court/);
  assert.match(html, /Extra check, doesn't delay you\./);
  assert.match(html, /DigiLocker details match/);
  assert.doesNotMatch(html, /Final approval/);
  data.status.final_approval.waiting=true;
  assert.match(render({data,safe:String}), /Final approval/);
  // verify-screen-reorg: the optional checks do not hold the Background checks roll-up back (Criminal court is the only required one)
  const fold = html.slice(html.indexOf('id="verification-checks"'), html.indexOf('</summary>', html.indexOf('id="verification-checks"')));
  assert.match(fold, />Done</);
});
