// dec3 phone fixes (owner, 3 Dec): sign-up "Previous step" > Save, and the Stats / date preferences forms.
import test from 'node:test';
import assert from 'node:assert/strict';
import {snapshotDraft, restoreDraft} from '../src/signup.js';
import {editableFieldsForm, changedFields, NEVER_MARRIED} from '../src/statsFields.js';
import {render as signupStats, fieldErrors, savedStats, GROUPS, LABELS} from '../src/signupStats.js';
import {render as datePrefs} from '../src/datePreferences.js';
import {chipGroup, stepper, sectionCard, progressBar, answeredText} from '../src/ui/limitChoice.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const box = (name, value, checked = false) => ({name, type: 'checkbox', value, checked});
const text = (name, value) => ({name, type: 'text', value, checked: false});

test('C3: unsaved answers come back by NAME, so a longer or shorter list never shifts other fields', () => {
  // Captured with three meet places on screen (a city chosen but not saved yet)...
  const before = [text('age', '31'), box('s__neighbourhoods', 'a', true), box('s__neighbourhoods', 'b'), box('s__neighbourhoods', 'c'),
    box('s__budget', '₹ · under 800', true), box('s__budget', '₹₹ · 800 – 2,000'), box('s__religion', 'Hindu', true), box('s__religion', 'Sikh')];
  const draft = snapshotDraft(before);
  // ...and put back after a re-render that shows NO meet places yet (the saved city has none).
  const after = [text('age', ''), box('s__budget', '₹ · under 800'), box('s__budget', '₹₹ · 800 – 2,000'), box('s__religion', 'Hindu'), box('s__religion', 'Sikh')];
  restoreDraft(after, draft);
  assert.equal(after[0].value, '31');
  assert.deepEqual(after.slice(1).map((b) => [b.value, b.checked]),
    [['₹ · under 800', true], ['₹₹ · 800 – 2,000', false], ['Hindu', true], ['Sikh', false]]);   // values never rewritten
  // The old positional restore would have given the budget boxes the meet places' values: prove the list differs.
  assert.notEqual(before.length, after.length);
});

const rows = (over = {}) => [
  {key: 'marital_history', value: 'Never married', editable: true}, {key: 'has_children', value: 'Yes', editable: true},
  {key: 'children_count', value: 2, editable: true}, {key: 'religion', value: ['Hindu'], editable: true},
  {key: 'budget', value: ['B1', 'B2'], editable: true}, {key: 'weight_kg', value: 70, editable: true},
  {key: 'languages', value: [], editable: true}, ...Object.entries(over).map(([key, value]) => ({key, value, editable: true}))];
const options = {marital_history: ['Never married', 'Divorced', 'Widowed'], has_children: ['No', 'Yes'], religion: ['Hindu', 'Muslim', 'Sikh'],
  budget: ['B1', 'B2', 'B3'], languages: ['English', 'Hindi', 'Tamil', 'Telugu', 'Kannada', 'Bengali', 'Marathi', 'Punjabi', 'Gujarati']};

test('a legacy signup draft keeps the budget and maps the previous work category', async () => {
  const {apply} = await import('../src/ui/signupDraft.js');
  const elements = [{name:'s__budget', type:'checkbox', value:'B1', checked:false},
    {name:'s__budget', type:'checkbox', value:'Any', checked:false},
    {name:'s__employment_category', type:'select-one', value:''}];
  apply({elements}, {s__budget:'B1', s__employment_category:'Freelancer'});
  assert.equal(elements[0].checked,true);
  assert.equal(elements[1].checked,false);
  assert.equal(elements[2].value,'Self-employed');
});

test('Home Stats editor: section cards, multiple budgets, "1 of 2 chosen", never married hides children, stepper with unit', () => {
  const html = editableFieldsForm({rows: rows(), options, ranges: {weight_kg: [40, 150], children_count: [1, 10]}}, safe, 'f');
  assert.equal((html.match(/data-form-section/g) || []).length, 3);                       // About you, Lifestyle, Languages and food
  assert.match(html, /About you[\s\S]*Lifestyle[\s\S]*Languages and food/);
  assert.match(html, /<input type="checkbox" name="budget" value="B1" checked/);              // multiple bands
  assert.match(html, /name="budget" value="B2" checked/);                          // keep all saved bands
  assert.match(html, /data-limit="2" data-limit-name="religion"/);
  assert.match(html, /1 of 2 chosen/);
  assert.match(html, /data-has-children hidden disabled/);                                // never married: not asked
  assert.match(html, /data-never-married-note >/);                                        // the short note shows
  assert.match(html, /data-children-count hidden/);
  assert.match(html, /data-stepper[\s\S]*name="weight_kg"[\s\S]*stepper-unit[^>]*>kg</);
  assert.match(html, /data-chip-filter/);                                                 // nine languages: a filter box
  assert.match(html, /data-savebar[\s\S]*Save changes/);
  assert.equal((html.match(/type="submit"/g) || []).length, 1);                          // one Save
  const divorced = editableFieldsForm({rows: rows({}).map((r) => (r.key === 'marital_history' ? {...r, value: 'Divorced'} : r)), options, ranges: {}}, safe, 'f');
  assert.doesNotMatch(divorced, /data-has-children hidden/);
  assert.match(divorced, /data-never-married-note hidden/);
});

test('Home Stats editor: a single budget is still sent as a one-item list, and only when changed', () => {
  const data = {rows: rows(), options, ranges: {}};
  const form = (entries) => Object.assign(entries, {names: [...new Set(entries.map(([k]) => k))]});
  globalThis.FormData = class { constructor(f) { this.f = f; } entries() { return this.f[Symbol.iterator](); } };
  assert.deepEqual(changedFields(form([['budget', 'B1'], ['religion', 'Hindu']]), data).fields, {budget: ['B1']});   // saved [B1,B2] -> [B1]
  assert.deepEqual(changedFields(form([['budget', 'B3'], ['religion', 'Hindu']]), data).fields, {budget: ['B3']});
  assert.equal(NEVER_MARRIED, 'Never married');
});

test('Work & education has the same three answers in signup, Review Stats and matched view', () => {
  assert.deepEqual(GROUPS.work, ['education', 'employment_category', 'income_band']);
  const fields = {education: ["Master's"], employment_category: ['Business owner'], income_band: ['under 12L']};
  for (const income_band of [null, 'under 12L']) {
    const values = {education: "Master's", employment_category: 'Business owner', income_band,
      profession: 'Legacy title', employer: 'Legacy company'};
    const rows = Object.entries(values).map(([key, value]) => ({key, value, editable: true}));
    const dashboardStats = {rows, options: fields};
    for (const html of [
      signupStats({safe, data: {values, options: {fields}}}),
      editableFieldsForm(dashboardStats, safe, 'dashboard-stats-form', {groups: GROUPS, labels: LABELS, values, health: ''}),
      savedStats({safe, dashboardStats, profile: values}),
    ]) {
      const work = html.split('Work &amp; education')[1].split('</details>')[0];
      assert.match(work, /Education.*Employment category.*Salary band/s);
      assert.ok(work.includes(income_band ? '3 of 3 answered' : '2 of 3 answered'));
      assert.doesNotMatch(html, /profession|employer|Legacy title|Legacy company/i);
    }
  }
});

test('sign-up Stats: section cards with counts, the overall bar, one Save, never married note, errors under their field', () => {
  const data = {values: {city: 'Bangalore', marital_history: 'Never married', religion: ['Hindu'], budget: ['B1']},
    options: {cities: [{name: 'Bangalore'}], gender: ['female', 'male'], fields: options, ranges: {height_cm: [140, 210]}, neighbourhoods_by_city: {}},
    _fieldErrors: {religion: 'Religion: choose up to two.'}};
  const html = signupStats({data, safe});
  assert.match(html, /data-form-progress data-live/);
  assert.match(html, /answered/);
  assert.equal((html.match(/type="submit"/g) || []).length, 1);
  assert.match(html, /data-has-children hidden/);
  assert.match(html, /data-error-for="religion" role="alert"><i class="icon-slot q-error-icon" data-icon="warning"[\s\S]*Religion: choose up to two\./);
  assert.match(html, /id="signup-background" data-form-section open/);   // the section with an error opens
  assert.doesNotMatch(html, /id="signup-optional"/);
  assert.match(html, /name="s__budget" value="B1" checked/);
  assert.match(html, /type="checkbox" name="s__budget"/);
  assert.deepEqual(fieldErrors('Food budget per person: choose one; Religion: choose up to two.').byField,
    {budget: 'Food budget per person: choose one', religion: 'Religion: choose up to two.'});
  assert.equal(fieldErrors('Something else.').general, 'Something else.');
});

test('date preferences: multiple budgets in a dropdown; cuisine chips; meet chips with the count', () => {
  const html = datePrefs({values: {budget: ['B2', 'B1'], cuisine: ['Thai'], neighbourhoods: ['x']}, missing: [], labels: {},
    options: {neighbourhoods: [{id: 'x', name: 'Whitefield (ITPL and Hope Farm)'}], diet: ['Vegan'], cuisine: ['Thai', 'Italian'], budget: ['B1', 'B2']}, city: 'Bangalore'}, safe);
  assert.match(html, /<input type="checkbox" name="budget" value="B2" checked/);
  assert.match(html, /name="budget" value="B1" checked/);
  assert.match(html, /1 of 5 chosen/);
  assert.match(html, /class="chip-option limit-chip is-selected"><input type="checkbox" name="cuisine" value="Thai" checked/);
  assert.match(html, /data-savebar[\s\S]*Save date preferences[\s\S]*Not now/);
});

test('the kit: errors carry an icon and aria-live; steppers and sections', () => {
  const g = chipGroup({name: 'x', legend: 'Pick', items: [{value: 'a', label: 'A'}], chosen: [], safe, error: 'Choose one.'});
  assert.match(g, /class="q-error" id="q-x-err" aria-live="polite" data-error-for="x" role="alert"><i class="icon-slot q-error-icon" data-icon="warning"/);
  assert.match(g, /aria-describedby="q-x-err"/);
  assert.match(stepper({name: 'w', label: 'Weight', value: 70, min: 40, max: 150, unit: 'kg', safe}), /data-step="-1"[\s\S]*value="70" min="40" max="150"[\s\S]*data-step="1"/);
  assert.match(sectionCard({title: 'T', body: 'b', answered: 3, total: 5, safe}), /3 of 5 answered/);
  assert.match(progressBar({answered: 1, total: 4, safe}), /aria-valuenow="1"[\s\S]*--p:0\.250/);
  assert.equal(answeredText(3, 5), '3 of 5 answered');
});
