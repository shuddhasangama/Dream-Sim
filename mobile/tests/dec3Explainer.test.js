// dec3 batch item 1a: one shared "How it works" dropdown, on every page listed, with each page's real rules.
import test from 'node:test';
import assert from 'node:assert/strict';
import {explainer, isOpen, remember} from '../src/ui/explainer.js';
import {pageExplainer, EXPLAINER_PAGES} from '../src/explainers.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
function stores() {
  const mk = () => { const m = new Map(); return {getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: (k) => m.delete(k)}; };
  globalThis.sessionStorage = mk(); globalThis.localStorage = mk();
}

test('every listed page has one', () => {
  assert.deepEqual(EXPLAINER_PAGES.sort(), ['chemistry', 'guru', 'payments', 'reach', 'stats', 'verify', 'vision', 'week']);
});

test('accessible header: full-row button, aria-expanded/controls, region, numbered steps', () => {
  stores();
  const html = explainer({id: 'how-x', title: 'How X works', chip: 'Weekly', steps: [['One', 'a'], ['Two', 'b']]}, safe);
  assert.match(html, /<button type="button" class="explainer-head" id="how-x-head" aria-expanded="true" aria-controls="how-x-body">/);
  assert.match(html, /role="region" aria-labelledby="how-x-head"/);
  assert.match(html, /data-icon="info"/);
  assert.match(html, /class="explainer-chip">Weekly</);
  assert.equal(html.split('<li>').length - 1, 2);
  assert.match(html, /<ol class="explainer-steps">/);
});

test('first sight open; once seen, closed by default; the session remembers the member\'s choice', () => {
  stores();
  assert.equal(isOpen('how-week'), true);
  remember('how-week', true);                                     // seen while open
  globalThis.sessionStorage = {getItem: () => null, setItem() {}}; // a new session
  assert.equal(isOpen('how-week'), false);
  stores(); remember('how-reach', false); assert.equal(isOpen('how-reach'), false);
  remember('how-reach', true); assert.equal(isOpen('how-reach'), true);
});

test('the text follows each page\'s real rules', () => {
  stores();
  assert.match(pageExplainer('week', safe), /12:00 on Monday, Tuesday and Wednesday/);
  assert.match(pageExplainer('reach', safe, {unverified: false}), /Only verified members are counted/);
  assert.match(pageExplainer('reach', safe, {unverified: true}), /unverified members are included/);
  assert.match(pageExplainer('chemistry', safe, {data: {min_activities: 5}}), /at least 5 activities/);
  assert.match(pageExplainer('chemistry', safe, {data: {}}), /at least 4 activities/);
  assert.match(pageExplainer('vision', safe), /Emotional intimacy plus at least one more pillar/);
  assert.match(pageExplainer('vision', safe), /Sunday 9pm to Monday 11am/);
  assert.match(pageExplainer('stats', safe), /Age, education, nationality, profession and income band/);
  const verify = pageExplainer('verify', safe);
  for (const step of ['Payment', 'DigiLocker', 'Live face check', 'Avatar', 'Background checks']) assert.match(verify, new RegExp(`<strong>${step}</strong>`));
  assert.equal(pageExplainer('nope', safe), '');
});

// CI #98 follow-up: a video inside an animated "How it works" fold is paused at the start of closing.
test('closing an explainer pauses any video inside it at once', async () => {
  const {bindExplainers} = await import('../src/ui/explainer.js');
  let paused = 0;
  const video = {pause: () => { paused += 1; }};
  const listeners = {};
  const head = {dataset: {}, getAttribute: () => 'true', setAttribute() {}, addEventListener: (t, f) => { listeners[t] = f; }};
  const body = {hidden: false, scrollHeight: 100, querySelectorAll: (sel) => (sel === 'video' ? [video] : []), animate: () => ({})};
  const box = {dataset: {explainer: 'week'}, classList: {contains: () => true, toggle() {}}, querySelector: (sel) => (sel.includes('head') ? head : body)};
  const root = {querySelectorAll: () => [box]};
  bindExplainers(root);
  listeners.click();
  assert.equal(paused, 1);
});
