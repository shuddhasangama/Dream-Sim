// dec3 (scroll jump on Home resume): an anchor in the middle of an entrance animation (translateY) is not a
// moved element. The scroll keeper measures its layout place, so the page never follows the animation.
import test from 'node:test';
import assert from 'node:assert/strict';
import {snapshot, restore, layoutTop} from '../src/ui/keepView.js';

function fakeRoot(card) {
  return {querySelectorAll: (sel) => (sel === 'details' ? [] : [card])};
}
function card(top, transform) {
  return {id: 'home-next', dataset: {}, tagName: 'SECTION', getBoundingClientRect: () => ({top, bottom: top + 100, height: 100}), transform};
}
function win(y) {
  const w = {scrollY: y, calls: [], scrollTo: (x, to) => { w.calls.push(to); w.scrollY = to; }, getComputedStyle: (el) => ({transform: el.transform || 'none'})};
  return w;
}

test('layoutTop removes the element\'s own translate', () => {
  const w = win(0);
  assert.equal(layoutTop(card(108, 'matrix(1, 0, 0, 1, 0, 8)'), w), 100);
  assert.equal(layoutTop(card(100, 'none'), w), 100);
  assert.equal(layoutTop(card(108, 'matrix3d(1,0,0,0,0,1,0,0,0,0,1,0,0,8,0,1)'), w), 100);
});

test('a repaint whose anchor is mid-rise does not scroll the page', () => {
  const w = win(400);
  const snap = snapshot(fakeRoot(card(100, 'none')), w);
  restore(fakeRoot(card(108, 'matrix(1, 0, 0, 1, 0, 8)')), snap, w);
  assert.deepEqual(w.calls, []);
  assert.equal(w.scrollY, 400);
});

test('a real move above the anchor is still followed', () => {
  const w = win(400);
  const snap = snapshot(fakeRoot(card(100, 'none')), w);
  restore(fakeRoot(card(140, 'none')), snap, w);
  assert.deepEqual(w.calls, [440]);
});
