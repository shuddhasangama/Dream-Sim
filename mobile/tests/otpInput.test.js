// quick-fixes item 12: the shared code-cells component. Pure logic + markup, plus the paint layer with a tiny fake.
import test from 'node:test';
import assert from 'node:assert/strict';
import {sanitize, cellStates, isComplete, render, paint} from '../src/ui/otpInput.js';

test('typing fills one cell per digit; the next cell is active', () => {
  let value = '';
  for (const d of '1234') value = sanitize(value + d);
  assert.equal(value, '1234');
  const cells = cellStates(value, 6, true);
  assert.deepEqual(cells.map((c) => c.digit), ['1', '2', '3', '4', '', '']);
  assert.deepEqual(cells.map((c) => c.active), [false, false, false, false, true, false]);
  assert.equal(isComplete(value), false);
});

test('Backspace clears the last digit', () => {
  const before = cellStates('123456', 6, true);
  assert.equal(before[5].active, true);                       // complete: the last cell stays active
  const after = cellStates(sanitize('123456'.slice(0, -1)), 6, true);
  assert.deepEqual(after.map((c) => c.digit), ['1', '2', '3', '4', '5', '']);
  assert.equal(after[5].active, true);
});

test('paste with spaces or dashes fills all cells, digits only; extra digits are dropped', () => {
  for (const pasted of ['123456', '123 456', ' 12-34-56 ', 'Code: 123456.', '1234567890']) {
    assert.equal(sanitize(pasted), '123456', pasted);
    assert.equal(isComplete(pasted), true, pasted);
  }
});

test('non-digits are ignored', () => {
  assert.equal(sanitize('a1b2c3'), '123');
  assert.equal(sanitize('١٢٣'), '');                            // only ASCII digits reach the server
  assert.equal(sanitize(null), '');
});

test('the length is a parameter (4 or 6)', () => {
  assert.equal(sanitize('123456', 4), '1234');
  assert.equal(cellStates('12', 4).length, 4);
  assert.equal(isComplete('1234', 4), true);
  const html = render({id: 'pin', length: 4});
  assert.equal((html.match(/class="otp-cell"/g) || []).length, 4);
  assert.match(html, /maxlength="4"/);
});

test('one real, labelled-by-id input: numeric, one-time-code autofill, never display:none', () => {
  const html = render({id: 'credential', describedBy: 'otp-hint', error: true});
  assert.equal((html.match(/<input/g) || []).length, 1);
  for (const attr of ['id="credential"', 'name="code"', 'inputmode="numeric"', 'autocomplete="one-time-code"', 'pattern="[0-9]*"', 'maxlength="6"',
                      'aria-describedby="otp-hint"', 'aria-invalid="true"', 'required']) assert.ok(html.includes(attr), attr);
  assert.match(html, /class="otp is-error"/);
  assert.match(html, /<div class="otp-cells" aria-hidden="true">/);
  assert.doesNotMatch(html, /display:\s*none|type="hidden"|<input[^>]*\shidden[\s>]/);   // the cells are aria-hidden; the input never is
  assert.doesNotMatch(render({id: 'x"><script>'}), /<script>/);    // ids are escaped
});

test('paint keeps digits only in the input and draws each cell', () => {
  const cls = () => { const set = new Set(); return {toggle: (n, on) => (on ? set.add(n) : set.delete(n)), has: (n) => set.has(n)}; };
  const cells = Array.from({length: 6}, () => ({textContent: '', classList: cls()}));
  const input = {value: '12 3a'};
  const wrapper = {dataset: {otpLength: '6'}, classList: cls(), querySelector: () => input, querySelectorAll: () => cells};
  paint(wrapper);
  assert.equal(input.value, '123');
  assert.deepEqual(cells.map((c) => c.textContent), ['1', '2', '3', '', '', '']);
  assert.equal(cells[2].classList.has('is-filled'), true);
  assert.equal(wrapper.classList.has('is-complete'), false);
  input.value = '123456'; paint(wrapper);
  assert.equal(wrapper.classList.has('is-complete'), true);
});
