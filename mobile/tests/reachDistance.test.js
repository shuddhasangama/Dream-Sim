// quick-fixes item 16 (owner, 2 Dec): REACH distance — the readout, quick picks, thumbs that never cross,
// clamping and 10 km steps, the stepped distance scale, one debounced preview while dragging (cached), the
// impact line, and the zero card that never shows two buttons doing the same thing.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readout, chipValue, quickRange, moveThumb, snap, toPct, fromPct, scaleFor, valueText, impactLine, debounce, previewCache, nextStop} from '../src/ui/rangeSlider.js';
import {zeroButtons} from '../src/screens/reach.js';

const DIST = {key: 'distance_km', label: 'Distance', unit: 'km', min: 0, max: 1600, step: 10, current: [0, 40], ignored: false};
const AGE = {key: 'age', label: 'Age', unit: 'yrs', min: 21, max: 80, step: 1, current: [27, 42], ignored: false};

test('readout and chip read the Indian way', () => {
  assert.equal(readout(DIST, 0, 40), 'Up to 40 km');
  assert.equal(readout(DIST, 10, 40), '10–40 km');
  assert.equal(readout(DIST, 0, 1600), 'Up to 1,600 km');
  assert.equal(chipValue(DIST, 0, 40), 'up to 40 km');
  assert.equal(chipValue({...DIST, ignored: true}, 0, 40), 'Any');
  assert.equal(chipValue(AGE, 27, 42), '27–42 yrs');                     // other sliders unchanged
  assert.equal(valueText(DIST, 40), '40 kilometres');
  assert.equal(valueText(DIST, 1600), '1,600 kilometres');
});

test('quick picks set the right range', () => {
  for (const km of [10, 25, 50, 100]) assert.deepEqual(quickRange(DIST, km), [0, km]);
  assert.deepEqual(quickRange({...DIST, max: 80}, 100), [0, 80]);
  assert.equal(nextStop(40), 50);
  assert.equal(nextStop(100), 200);
  assert.equal(nextStop(1600), null);
});

test('thumbs never cross, values clamp to 0-1,600 and snap to 10 km', () => {
  assert.deepEqual(moveThumb(10, 40, 'lo', 90, DIST), [40, 40]);          // the low thumb stops at the high one
  assert.deepEqual(moveThumb(10, 40, 'hi', 0, DIST), [10, 10]);           // and the other way round
  assert.deepEqual(moveThumb(0, 40, 'hi', 47, DIST), [0, 50]);
  assert.equal(snap(-30, DIST), 0);
  assert.equal(snap(99999, DIST), 1600);
  assert.equal(snap(13, DIST), 10);
  assert.equal(snap(25, DIST), 25);                                       // a quick stop stays exact
  assert.equal(snap(35, DIST), 40);                                       // half up, the same as the server
  assert.equal(snap(38.4, AGE), 38);
});

test('the distance scale gives everyday distances room; other sliders stay linear', () => {
  const sc = scaleFor(DIST);
  assert.equal(toPct(0, sc), 0);
  assert.equal(toPct(1600, sc), 100);
  assert.ok(toPct(50, sc) > 30, 'old linear scale put 50 km at 3 %');
  for (const v of [0, 10, 40, 100, 250, 1000, 1600]) assert.equal(fromPct(toPct(v, sc), sc, DIST), v);
  assert.ok(Math.abs(toPct(38, scaleFor(AGE)) - 28.81) < 0.05);           // 38 on 21-80
});

test('one debounced request while dragging, and the cache never repeats one', async () => {
  const pending = [];
  const timers = {set: (fn) => { pending.push(fn); return pending.length; }, clear: (id) => { pending[id - 1] = null; }};
  const calls = [];
  const fire = debounce((lo, hi) => calls.push([lo, hi]), 300, timers);
  for (let hi = 40; hi <= 100; hi += 10) fire(0, hi);                     // a drag across 7 positions
  pending.filter(Boolean).forEach((fn) => fn());
  assert.deepEqual(calls, [[0, 100]]);
  let fetched = 0;
  const preview = previewCache(async () => { fetched += 1; return {mutual_open: 5}; });
  await preview('distance_km', 0, 50); await preview('distance_km', 0, 50); await preview('distance_km', 0, 100);
  assert.equal(fetched, 2);
});

test('impact line', () => {
  assert.equal(impactLine(12, 40, 20, 100), '12 people fit at 40 km · +8 at 100 km');
  assert.equal(impactLine(1, 40, 1, 50), '1 person fits at 40 km');
  assert.equal(impactLine(1200, 500, 1500, 1000), '1,200 people fit at 500 km · +300 at 1,000 km');
  assert.equal(impactLine(null, 40), '');
});

test('the zero card never shows two buttons with the same action', () => {
  const key = (b) => (b.kind === 'widen' ? `widen:${b.to}` : `${b.action}|${b.filter}`);
  const cases = [
    {fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Widen your distance'}], widen_to: 50},
    {fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Widen your distance'}, {action: 'open_filters', filter: 'distance_km', label: 'Widen your distance'}, {action: 'finish_verification', label: 'Finish verification'}], widen_to: 100},
    {fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Change your distance filter'}]},
    {fixes: [{action: 'open_filters', filter: 'age', label: 'Change your age filter'}, {action: 'finish_verification', label: 'Finish verification'}]},
  ];
  for (const zero of cases) {
    const buttons = zeroButtons(zero);
    const keys = buttons.map(key), labels = buttons.map((b) => b.label);
    assert.equal(new Set(keys).size, keys.length, JSON.stringify(buttons));
    assert.equal(new Set(labels).size, labels.length);
    assert.equal(buttons.filter((b) => b.primary).length, 1);              // exactly one primary
  }
  const [primary, secondary] = zeroButtons(cases[0]);
  assert.deepEqual([primary.kind, primary.label, primary.to], ['widen', 'Widen to 50 km', 50]);
  assert.deepEqual([secondary.kind, secondary.label, secondary.primary], ['fix', 'Adjust', false]);
});
