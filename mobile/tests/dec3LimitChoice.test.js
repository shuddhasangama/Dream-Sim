// dec3 batch (date preferences): "Where would you like to meet? (up to three)" — count shown, a 4th tap is
// undone with a gentle line, and the question never silently disappears.
import test from 'node:test';
import assert from 'node:assert/strict';
import {limitGroup, countText, limitText} from '../src/ui/limitChoice.js';
import {render} from '../src/datePreferences.js';
import {neighbourhoodFields} from '../src/signupStats.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const places = ['a', 'b', 'c', 'd'].map((x) => ({value: x, label: 'Place ' + x}));

test('the count is shown from the first render', () => {
  const html = limitGroup({name: 'n', legend: 'Where', items: places, chosen: ['a', 'b'], max: 3, safe});
  assert.match(html, /2 of 3 chosen/);
  assert.equal(html.split('type="checkbox"').length - 1, 4);
  assert.match(html, /data-limit="3"/);
  assert.equal(countText(0, 3), '0 of 3 chosen');
  assert.equal(limitText(3), 'You can choose up to three. Untick one to choose another.');
});

test('the date preferences sheet always asks the question, even with no list for the city', () => {
  const base = {values: {}, options: {diet: [], cuisine: [], budget: []}, missing: []};
  const none = render({...base, city: null}, safe);
  assert.match(none, /Where would you like to meet\?/);
  assert.match(none, /Add your city in Stats/);
  const listed = render({...base, city: 'Bangalore', options: {...base.options, neighbourhoods: [{id: 'x', name: 'Indiranagar'}]}, values: {neighbourhoods: ['x']}}, safe);
  assert.match(listed, /1 of 3 chosen/);
  assert.match(listed, /Indiranagar/);
});

test('sign-up: the list follows the city it is given', () => {
  const opts = {neighbourhoods_by_city: {Bangalore: [{id: 'x', name: 'Indiranagar'}]}};
  assert.match(neighbourhoodFields('Bangalore', [], opts, safe), /Indiranagar/);
  assert.match(neighbourhoodFields('', [], opts, safe), /Choose your city in Basics/);
});

test('a 4th tap is undone with the gentle line, and the count stays at 3', () => {
  // Minimal DOM: a fieldset with 4 boxes, three ticked.
  const listeners = {}; const boxes = places.map((p, i) => ({name: 'n', value: p.value, checked: i < 3}));
  const count = {textContent: ''}, note = {textContent: '', classList: {add() {}, remove() {}}, offsetWidth: 0};
  const group = {dataset: {limit: '3', limitName: 'n'}, classList: {toggle() {}}, addEventListener: (n, fn) => { listeners[n] = fn; },
    querySelectorAll: () => boxes, querySelector: (q) => (q === '.limit-count' ? count : q === '.limit-note' ? note : null)};
  return import('../src/ui/limitChoice.js').then(({bindLimits}) => {
    bindLimits({querySelectorAll: () => [group]});
    assert.equal(count.textContent, '3 of 3 chosen');
    boxes[3].checked = true; listeners.change({target: boxes[3]});
    assert.equal(boxes[3].checked, false);
    assert.equal(count.textContent, '3 of 3 chosen');
    assert.equal(note.textContent, limitText(3));
    boxes[0].checked = false; listeners.change({target: boxes[0]});
    assert.equal(count.textContent, '2 of 3 chosen'); assert.equal(note.textContent, '');
  });
});
