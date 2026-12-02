// next-fixes item 10 (owner, 2 Dec): background refresh is invisible. Pure parts here (no DOM library in this
// suite): an unchanged refresh never touches the DOM at all, and the Verification poll backs off while nothing
// changes and pauses while hidden. The in-place patch itself runs in a real DOM in e2e/quiet-refresh.spec.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import {quietPaint} from '../src/ui/quietPaint.js';
import {schedulePoll, pollGap, POLL_GAPS} from '../src/screens/verification.js';

test('an unchanged refresh does not touch the DOM: not one property of the root is read or written', () => {
  const touched = [];
  const root = new Proxy({}, {get(_, k) { touched.push(['get', k]); return undefined; }, set(_, k) { touched.push(['set', k]); return true; }});
  const html = '<main class="container"><section class="card"><h2>Court record</h2><p>Checking with our partner</p></section></main>';
  assert.equal(quietPaint(root, html, html), 'same');
  assert.deepEqual(touched, []);
});

test('no previous paint for this screen: the caller paints in full', () => {
  assert.equal(quietPaint({}, '<p>a</p>', null), 'full');
  assert.equal(quietPaint(null, '<p>a</p>', '<p>a</p>'), 'full');
});

test('the Verification poll backs off while each answer is the same, and starts at 5 s again on a change', () => {
  assert.deepEqual(POLL_GAPS, [5000, 10000, 20000, 30000]);
  assert.equal(pollGap(0), 5000); assert.equal(pollGap(2), 20000); assert.equal(pollGap(9), 30000);
  const gaps = [];
  const w = {document: {hidden: false}, setTimeout(fn, ms) { gaps.push(ms); return gaps.length; }, clearTimeout() {}, dispatchEvent() {}};
  const running = {face: {state: 'retrieving'}};
  for (let i = 0; i < 5; i += 1) schedulePoll(running, w);
  assert.deepEqual(gaps, [5000, 10000, 20000, 30000, 30000]);
  schedulePoll({face: {state: 'retrieving'}, results: [{operation: 'fir_result', state: 'pending'}]}, w);   // the status moved
  assert.equal(gaps.at(-1), 5000);
  assert.equal(schedulePoll(running, {...w, document: {hidden: true}}), false);    // hidden / screen off: no poll
  schedulePoll(running, w);
  assert.equal(gaps.at(-1), 5000);                                                 // visible again: starts quick
});
