// chemistry-ui: the shared collapsible / chevron helper (ui/collapsible.js). No DOM library here, so a
// tiny fake element stands in for the button, its section and its body.
import test from 'node:test';
import assert from 'node:assert/strict';
import {summaryChevron, chevronButton, section, setOpen, bindCollapsibles, openIds, buttonLabel} from '../src/ui/collapsible.js';

function fakeEl(attrs = {}) {
  const a = {...attrs}, listeners = {};
  return {
    attrs: a, dataset: {}, listeners,
    getAttribute: (k) => (k in a ? a[k] : null), setAttribute: (k, v) => { a[k] = String(v); }, removeAttribute: (k) => { delete a[k]; },
    addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn); }, click() { (listeners.click || []).forEach((fn) => fn()); },
  };
}
function fakeGroup(open = true) {
  const sectionEl = fakeEl({id: 'g1', 'data-open': String(open)}); sectionEl.id = 'g1';
  const body = fakeEl(open ? {} : {inert: ''});
  const button = fakeEl({'aria-expanded': String(open), 'aria-controls': 'g1-body', 'aria-label': buttonLabel(open, 'Outdoors')});
  button.dataset.collapsibleName = 'Outdoors';
  button.closest = (sel) => (sel === '.collapsible' ? sectionEl : null);
  button.ownerDocument = {getElementById: (id) => (id === 'g1-body' ? body : null)};
  const root = {querySelectorAll: (sel) => (sel === 'button[data-collapsible]' ? [button] : sel === '.collapsible[data-open="true"]' ? (sectionEl.attrs['data-open'] === 'true' ? [sectionEl] : []) : [])};
  return {root, button, body, sectionEl};
}

test('the summary chevron is our own icon, decorative, never the browser triangle', () => {
  const html = summaryChevron();
  assert.match(html, /class="summary-chevron" aria-hidden="true"/);
  assert.match(html, /icon-expand/);
  assert.doesNotMatch(html, /[▶▼▸⌄⌃]/);
});

test('the chevron button: 44 px class, aria-expanded, aria-controls and a Show / Hide label', () => {
  const open = chevronButton({controls: 'out-body', name: 'Outdoors', open: true});
  assert.match(open, /class="chevron-btn"/);
  assert.match(open, /aria-expanded="true" aria-controls="out-body" aria-label="Hide Outdoors"/);
  assert.match(chevronButton({controls: 'x', name: 'A <b>', open: false}), /aria-label="Show A &lt;b&gt;"/);   // escaped
});

test('section(): header with title, chip and chevron; a closed body is inert', () => {
  const html = section({id: 'g', title: 'Creative', body: '<p>x</p>', open: false, chip: '2 chosen'});
  assert.match(html, /<section class="collapsible" id="g" data-open="false">/);
  assert.match(html, /<h3 class="collapsible-title">Creative<\/h3><span class="collapsible-chip" data-collapsible-chip>2 chosen<\/span>/);
  assert.match(html, /aria-controls="g-body" aria-label="Show Creative"/);
  assert.match(html, /<div class="collapsible-body" id="g-body" inert>/);
  assert.doesNotMatch(section({id: 'g', title: 'T', body: '', open: true}), /inert/);
});

test('setOpen toggles aria-expanded, the label, the section state and inert together', () => {
  const {button, body, sectionEl} = fakeGroup(true);
  assert.equal(setOpen(button, false), false);
  assert.equal(button.getAttribute('aria-expanded'), 'false');
  assert.equal(button.getAttribute('aria-label'), 'Show Outdoors');
  assert.equal(sectionEl.getAttribute('data-open'), 'false');
  assert.equal(body.getAttribute('inert'), '');
  setOpen(button, true);
  assert.equal(button.getAttribute('aria-label'), 'Hide Outdoors');
  assert.equal(body.getAttribute('inert'), null);
});

test('bindCollapsibles: a click toggles, onToggle reports it, binding twice adds no second listener', () => {
  const {root, button} = fakeGroup(true);
  const seen = [];
  assert.equal(bindCollapsibles(root, {onToggle: (id, open) => seen.push([id, open])}), 1);
  assert.equal(bindCollapsibles(root, {onToggle: () => seen.push('twice')}), 0);
  button.click();
  assert.deepEqual(seen, [['g1', false]]);
  assert.deepEqual(openIds(root), []);
  button.click();
  assert.deepEqual(seen, [['g1', false], ['g1', true]]);
  assert.deepEqual(openIds(root).length, 1);
});
