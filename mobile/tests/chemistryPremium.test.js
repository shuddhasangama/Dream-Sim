// chemistry-ui: presentation only. Every activity in exactly one group (never lost), own activities
// last, real radio groups, counter + ring text, our icons, and no browser triangle or native select.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, grouped, ringText, ringPercent, activityIcon, GROUPS} from '../src/screens/chemistry.js';

const safe = (v) => String(v ?? '');
const CATALOGUE = ['Cooking', 'Hiking', 'Salsa', 'Tennis', 'Yoga', 'Photography', 'Board games', 'Live gigs', 'Cycling', 'Pottery', 'Stand-up', 'Scuba diving',
  'Running', 'Swimming', 'Badminton', 'Football', 'Cricket', 'Basketball', 'Fitness training', 'Reading', 'Movies', 'Music', 'Painting', 'Gardening',
  'Travel', 'Volunteering', 'Gaming', 'Walking'];
const buckets = [['good', 'star', 'Already good at it'], ['improve', 'improve', 'Want to improve'], ['maybe', 'maybe', 'Never considered, so maybe'], ['no', 'no', 'Not my cup of tea']];

test('all 28 catalogue activities sit in exactly one group; own and unknown ones go last', () => {
  const groups = grouped([...CATALOGUE, 'Kite flying', 'New catalogue item'], ['Kite flying']);
  const all = groups.flatMap((g) => g.items);
  assert.equal(all.length, 30);
  assert.equal(new Set(all).size, 30);
  assert.equal(groups.at(-1).key, 'own');
  assert.deepEqual(groups.at(-1).items, ['Kite flying', 'New catalogue item']);
  for (const [, , members] of GROUPS) for (const name of members) assert.ok(CATALOGUE.includes(name), name);
});

test('every catalogue activity has its own drawing; an own activity gets the sparkle', () => {
  for (const name of CATALOGUE) assert.notEqual(activityIcon(name), 'sparkle', name);
  assert.equal(activityIcon('Kite flying'), 'sparkle');
});

test('counter and ring: "3 of 4 chosen" under the minimum, then "N chosen"; the ring caps at 100', () => {
  assert.equal(ringText(3, 4), '3 of 4 chosen');
  assert.equal(ringText(6, 4), '6 chosen');
  assert.equal(ringPercent(3, 4), 75);
  assert.equal(ringPercent(9, 4), 100);
});

test('the screen: radio groups, groups with chips, our chevrons, no native select or triangle', () => {
  const html = render({safe, data: {activity_options: CATALOGUE, buckets, activities: {Cooking: 'good', Tennis: 'no'}, partner_any: [], custom_activities: []}});
  assert.match(html, /<h1 class="chem-title">Chemistry<\/h1>/);
  assert.match(html, /role="radiogroup" aria-label="Cooking: your answer"/);
  assert.match(html, /data-chem-ring-text aria-hidden="true">2 of 4 chosen</);
  assert.match(html, /stroke-dasharray="50 100"/);
  assert.match(html, /id="chem-group-active"[\s\S]*?data-collapsible-chip>1 chosen</);
  assert.match(html, /aria-label="Show Active and sport"/);
  assert.match(html, /class="summary-chevron"/);
  assert.match(html, /chem-add-card/);
  assert.doesNotMatch(html, /<select|id="chem-summary"|selected · minimum/);
  assert.doesNotMatch(html, /[⌄⌃▶▼]/);
  assert.match(html, /chem-screen chem-enter/);                                // the stagger plays on first arrival only
  assert.doesNotMatch(render({safe, data: {activity_options: CATALOGUE, buckets, activities: {}, _entered: true}}), /chem-enter/);
});

test('loading shows the layout-matched skeleton, never a bare "Loading…" card', () => {
  const html = render({safe, data: null});
  assert.match(html, /data-skeleton="chemistry"/);
  assert.match(html, /chem-sk-ring/);
});
