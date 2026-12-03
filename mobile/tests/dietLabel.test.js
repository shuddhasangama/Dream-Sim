// next-fixes item 8 (owner, 2 Dec): the diet stored as "Everything" reads "Non-vegetarian" in the app. The option
// VALUE sent back to the server stays "Everything" (no data migration; matching and REACH read the stored value).
import test from 'node:test';
import assert from 'node:assert/strict';
import {dietLabel, dietValue, optionLabel} from '../src/choiceLabels.js';
import {editableFieldsForm} from '../src/statsFields.js';
import {render as datePrefs} from '../src/datePreferences.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');

test('the label maps both ways and leaves other values alone', () => {
  assert.equal(dietLabel('Everything'), 'Non-vegetarian');
  assert.equal(dietValue('Non-vegetarian'), 'Everything');
  assert.equal(dietValue('non-vegetarian'), 'Everything');
  for (const v of ['Vegetarian', 'Vegan', 'Jain', 'Halal', 'Eggetarian', 'No red meat']) { assert.equal(dietLabel(v), v); assert.equal(dietValue(v), v); }
  assert.equal(optionLabel('religion', 'Everything'), 'Everything');      // only the diet field
  assert.deepEqual(optionLabel('diet', ['Vegan', 'Everything']), ['Vegan', 'Non-vegetarian']);
});

test('Stats: a saved Everything shows as Non-vegetarian, the option value stays Everything', () => {
  const html = editableFieldsForm({rows: [{key: 'diet', value: 'Everything', editable: true}],
    options: {diet: ['Vegetarian', 'Everything', 'Eggetarian']}, ranges: {}}, safe, 'f');
  // dec3 phone fixes (owner, 3 Dec; deliberately changed): one choice from five or fewer options shows as chips,
  // a longer list (the real diet list has seven) stays a select. Both read Non-vegetarian and keep the value.
  assert.match(html, /<input type="radio" name="diet" value="Everything" checked[^>]*><span class="chip-text">Non-vegetarian<\/span>/);
  assert.doesNotMatch(html, />Everything</);
  const long = editableFieldsForm({rows: [{key: 'diet', value: 'Everything', editable: true}],
    options: {diet: ['Vegetarian', 'Everything', 'Eggetarian', 'Vegan', 'Jain', 'Halal', 'No red meat']}, ranges: {}}, safe, 'f');
  assert.match(long, /<option value="Everything" selected>Non-vegetarian<\/option>/);
  assert.doesNotMatch(long, />Everything</);
});

test('date preferences show Non-vegetarian and post Everything', () => {
  const html = datePrefs({values: {diet: 'Everything', cuisine: [], budget: [], neighbourhoods: []}, missing: [], labels: {}, diet_locked: false,
    options: {neighbourhoods: [], diet: ['Vegetarian', 'Everything'], cuisine: [], budget: []}}, safe);
  assert.match(html, /<option value="Everything" selected>Non-vegetarian<\/option>/);
});
