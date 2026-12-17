import test from 'node:test';
import assert from 'node:assert/strict';
import {guruLine} from '../src/screens/payments.js';
import {render} from '../src/screens/guruGuide.js';

// The intro slides show on a first open only; this member has seen them.
Object.defineProperty(globalThis, 'localStorage', {value: {getItem: (k) => (k === 'dhashu.guruIntroSeen' ? '1' : null), setItem() {}, removeItem() {}}, configurable: true});
const END = Date.parse('2027-01-02T06:00:00Z') / 1000;           // 2 Jan 2027, 11:30 am IST
const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
const guru = (subscription) => render({data: {navigator: {enabled: true, subscription, topics: [{id: 'values', label: 'Values'}], history: [], memories: []}, journey_state: 'dating'}, safe, busy: false});

test('Previous gifts and expired plans have no billing card and never block Guru', () => {
  for (const state of ['free_access', 'free_for_all', 'free_ending', 'locked', 'not_subscribed']) {
    const sub = {required: true, locked: true, state, ends_at: END, offer: {amount:19900}};
    assert.equal(guruLine(sub), null);
    assert.match(guru(sub), /Free dating guide/);
    assert.doesNotMatch(guru(sub), /Subscribe|Renew|199|access until/i);
  }
});
