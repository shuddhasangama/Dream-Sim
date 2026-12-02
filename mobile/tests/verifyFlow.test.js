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

test('stepper: one "Your turn", Working while a partner works, Waiting for our team, Not started', () => {
  const data = {payment: {required: true, can_begin: true}, digilocker: {session: {identity: {age: 30}}}, bundle: {consented: true},
    face: {operation: 'liveness_secure', state: 'matched'}, avatar: {state: 'not_started'},
    results: [{operation: 'current_employer', state: 'not_confirmed'}, {operation: 'individual_result', state: 'outcome_unknown'}, {operation: 'fir_result', state: 'verified'}]};
  const s = Object.fromEntries(steps(data).map((x) => [x.key, x.status]));
  assert.deepEqual(s, {payment: 'done', digilocker: 'done', face: 'done', avatar: 'turn', checks: 'team'});
  const html = render({data, safe: (v) => String(v ?? '')});
  assert.equal((html.match(/class="primary"/g) || []).length <= 1, true);    // one primary button on the screen
  assert.match(html, /Step 4 of 5/);
  assert.doesNotMatch(html, /summary:before|>\+</);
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
