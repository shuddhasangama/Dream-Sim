// dec3 phone fixes K (owner, 3 Dec): Home "design A, progress rings", exactly. The render's rings (dasharray /
// dashoffset from the real %, colours, the approved part icons, status text) and the K2 motion gating
// (once per app session, never under reduced motion).
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {render, ringOffset, RING_DASH, RING_COLOR, motionGate, justDone, resetHomeMotion, weekLineText, partIcon} from '../src/screens/home.js';
import {icon} from '../src/icons.js';

const safe = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const ctx = (over = {}) => ({
  journey: {user: {user_id: 'u1', display_name: 'Asha Rao', bgv_status: 'verified'}},
  folds: {vision: {data: {goals: [{key: 'Intimacy', stance: ['Emotional']}, {key: 'Kids', stance: ['Adoption']}], template_label: 'Family'}},
    chemistry: {data: {activities: {a: 'good', b: 'good', c: 'no'}, min_activities: 5}}},
  statsSummary: {rows: [{key: 'age', value: 30}, {key: 'diet', value: 'Vegetarian'}, {key: 'education', value: ''}]},
  weekSummary: null, safe, busy: false, ...over,
});
const col = (html, key) => html.slice(html.indexOf(`data-ring="${key}"`) - 200, html.indexOf('</button>', html.indexOf(`data-ring="${key}"`)));
const ringValue = (html, key) => col(html, key).match(/<circle class="h-ring-value[^>]*>/)[0];

test('rings: 48-unit SVG, r=20 track and value 3.2 wide, dasharray 126, dashoffset from the real %, started at the top', () => {
  resetHomeMotion();
  const html = render(ctx());
  for (const key of ['vision', 'stats', 'chemistry']) {
    const c = col(html, key);
    assert.match(c, /<svg class="h-ring-svg" viewBox="0 0 48 48"/);
    assert.match(c, /<circle class="h-ring-track" cx="24" cy="24" r="20" fill="none" stroke="#F3DFD5" stroke-width="3.2"\/>/);
    const v = ringValue(html, key);
    assert.match(v, /r="20"/); assert.match(v, /stroke-width="3.2"/); assert.match(v, /stroke-linecap="round"/);
    assert.match(v, /stroke-dasharray="126"/); assert.match(v, /transform="rotate\(-90 24 24\)"/);
  }
  assert.equal(RING_DASH, 126);
  assert.match(ringValue(html, 'vision'), /stroke-dashoffset="0"/);                   // done: full ring
  assert.match(ringValue(html, 'chemistry'), new RegExp(`stroke-dashoffset="${ringOffset(60)}"`));   // 3 of 5 = 60%
  assert.match(ringValue(html, 'stats'), new RegExp(`stroke-dashoffset="${ringOffset(67)}"`));       // 2 of 3 = 67%
  assert.equal(ringOffset(0), 126); assert.equal(ringOffset(50), 63); assert.equal(ringOffset(100), 0); assert.equal(ringOffset(140), 0);
});

test('ring colours: terracotta when done, coral in progress, none when not started', () => {
  resetHomeMotion();
  const html = render(ctx({folds: {vision: {data: {goals: [{key: 'Intimacy', stance: ['Emotional']}, {key: 'Kids', stance: ['Adoption']}]}}, chemistry: {data: {activities: {}, min_activities: 4}}}}));
  assert.deepEqual(RING_COLOR, {done: '#9E4F35', progress: '#ed7658'});
  assert.match(ringValue(html, 'vision'), /stroke="#9E4F35"/);
  assert.match(ringValue(html, 'stats'), /stroke="#ed7658"/);
  assert.match(ringValue(html, 'chemistry'), /stroke="none"/);
  assert.match(col(html, 'chemistry'), /class="h-col is-todo/);
  const css = readFileSync(new URL('../src/home.css', import.meta.url), 'utf8');
  assert.match(css, /\.h-col\.is-done \.h-ring-value\{stroke:#9E4F35\}/);
  assert.match(css, /\.h-col\.is-progress \.h-ring-value\{stroke:#ed7658\}/);
  assert.match(css, /\.h-col\.is-progress \.h-ring-icon\{color:#ed7658\}/);
});

test('status lines keep the existing words and numbers (home-rings.spec reads "N of M")', () => {
  resetHomeMotion();
  const html = render(ctx());
  assert.match(col(html, 'vision'), /<span class="h-col-status"><i class="icon-slot" data-icon="check"[^>]*><\/i>Family · done<\/span>/);
  assert.match(col(html, 'stats'), /<span class="h-col-status">2 of 3 · finish<\/span>/);
  assert.match(col(html, 'chemistry'), /<span class="h-col-status">3 of 5 · finish<\/span>/);
  assert.match(html, /<h1 class="h-title">Asha, your profile is 1 of 3 complete<\/h1>/);
});

test('icons: the approved eye, person and star, one per ring, in the panel header and on the Next step card', () => {
  resetHomeMotion();
  const html = render(ctx());
  for (const key of ['vision', 'stats', 'chemistry']) assert.match(col(html, key), new RegExp(`<span class="h-ring-icon"><i class="icon-slot" data-icon="${key}"`));
  assert.match(icon('vision'), /<path d="M2 12s3\.6-6\.5 10-6\.5S22 12 22 12s-3\.6 6\.5-10 6\.5S2 12 2 12z"\/><circle cx="12" cy="12" r="3"\/>/);
  assert.match(icon('stats'), /<circle cx="12" cy="8" r="3\.5"\/><path d="M5 20c\.8-3\.6 3\.6-5\.5 7-5\.5s6\.2 1\.9 7 5\.5"\/>/);
  assert.match(icon('chemistry'), /<path d="M12 3l2\.2 5\.3L20 9l-4\.4 3\.8L17 19l-5-3-5 3 1\.4-6\.2L4 9l5\.8-\.7z"\/>/);
  assert.match(html, /<span class="h-part-head"><span class="part-icon h-part-icon" aria-hidden="true"><i class="icon-slot" data-icon="vision"/);
  assert.match(html, /<span class="part-icon h-next-icon" aria-hidden="true"><i class="icon-slot" data-icon="stats"/);   // the next gap is Stats
  assert.equal(partIcon('verify'), '<span class="part-icon" aria-hidden="true"><i class="icon-slot" data-icon="verified" aria-hidden="true"></i></span>');
  const css = readFileSync(new URL('../src/home.css', import.meta.url), 'utf8');
  assert.match(css, /left:50%;top:50%;width:32px;height:32px;transform:translate\(-50%,-50%\)/);   // exact centring
  assert.match(css, /width:32px;height:32px;transform:none;stroke-width:1\.7/);
  assert.match(css, /\.h-ring\{position:relative;display:block;flex:none;width:92px;height:92px/);
  assert.match(css, /@media \(max-width:359px\)\{\s*\.h-ring\{width:76px;height:76px\}/);
});

test('Next step: the dark card with the one charcoal pill, and the "your turn" ring', () => {
  resetHomeMotion();
  const html = render(ctx());
  assert.match(html, /<p class="h-next-eyebrow">NEXT STEP<\/p>/);
  assert.match(html, /<button type="button" class="primary h-next-go" id="home-next-step" data-step="stats">/);
  assert.match(col(html, 'stats'), /is-turn/);
  assert.doesNotMatch(col(html, 'chemistry'), /is-turn/);
  const css = readFileSync(new URL('../src/home.css', import.meta.url), 'utf8');
  assert.match(css, /linear-gradient\(150deg,#25211F 0%,#3A332F 100%\)/);
  // owner (3 Dec; deliberately changed): on the dark card the button is a white pill with charcoal text (design A)
  assert.match(css, /\.h-next \.h-next-go\.primary\{[^}]*background:#FCFBF9!important;color:#25211F!important/);
  assert.doesNotMatch(css, /\.h-next-go[^{]*\{[^}]*background(-color)?:\s*(#9E4F35|var\(--brand-terracotta)/);   // never terracotta
});

test('loading: the rings and the Next step card shimmer in the same layout, no data-ring until the data lands', () => {
  resetHomeMotion();
  const html = render(ctx({folds: {vision: {}, chemistry: {}}, statsSummary: undefined}));
  assert.match(html, /data-skeleton="rings" aria-busy="true"/);
  assert.equal((html.match(/class="h-col is-loading"/g) || []).length, 3);
  assert.equal((html.match(/data-ring=/g) || []).length, 0);
  assert.match(html, /<span class="h-ring is-sk"><svg class="h-ring-svg" viewBox="0 0 48 48"/);
  assert.match(html, /<section class="h-next is-sk" aria-hidden="true">/);
  assert.doesNotMatch(html, /hk-enter|is-animated/);   // the entrance waits for real data
});

test('motion: the entrance and ring fill play once per app session, never on a later re-render', () => {
  resetHomeMotion();
  const realNow = Date.now;
  try {
    Date.now = () => 1_000_000;
    const first = render(ctx());
    assert.match(first, /class="h-greet hk-enter hk-d1"/);
    assert.match(first, /class="h-rings hk-enter hk-d2"/);
    assert.match(first, /class="h-next hk-enter hk-d3"/);
    assert.match(first, /h-week hk-enter hk-d4/);
    assert.match(first, /class="h-ring-value is-animated"/);
    assert.equal(render(ctx()), first);                       // the busy + settled renders of that moment: identical
    Date.now = () => 1_000_000 + 5_000;                        // a background refresh later on
    const later = render(ctx());
    assert.doesNotMatch(later, /hk-enter|is-animated/);
  } finally { Date.now = realNow; }
  assert.equal(motionGate(false, {now: 9e12}), false);       // and it never comes back
  resetHomeMotion();
  assert.equal(motionGate(true, {now: 0}), false);            // a loading render never starts it
  assert.equal(motionGate(false, {now: 0}), true);
});

test('reduced motion: no entrance, no fill, no pop; the CSS turns every Home animation off', () => {
  resetHomeMotion();
  const realMM = globalThis.matchMedia;
  globalThis.matchMedia = (q) => ({matches: q.includes('reduce')});
  try {
    const html = render(ctx());
    assert.doesNotMatch(html, /hk-enter|is-animated|is-just-done/);
  } finally { globalThis.matchMedia = realMM; }
  resetHomeMotion();
  assert.equal(motionGate(false, {now: 0, reduced: true}), false);
  assert.equal(motionGate(false, {now: 1, reduced: false}), false);   // decided once for the session
  const css = readFileSync(new URL('../src/home.css', import.meta.url), 'utf8');
  const reduced = css.slice(css.indexOf('@media (prefers-reduced-motion:reduce)'));
  for (const sel of ['.hk-enter', '.h-ring .h-ring-value.is-animated', '.h-col.is-turn .h-ring::before', '.h-col.is-just-done .icon-slot', '.h-ring.is-sk .h-ring-track']) assert.ok(reduced.includes(sel), sel);
  assert.match(reduced, /animation:none!important/);
  assert.match(reduced, /\.h-col:active\{transform:none\}/);
});

test('a part that becomes done gets one check pop; the next render is calm', () => {
  resetHomeMotion();
  const p = (state) => [{part: {key: 'stats'}, c: {state}}];
  assert.deepEqual([...justDone(p('progress'), {now: 0, reduced: false})], []);
  assert.deepEqual([...justDone(p('done'), {now: 10, reduced: false})], ['stats']);
  assert.deepEqual([...justDone(p('done'), {now: 5000, reduced: false})], []);
  resetHomeMotion();
  assert.deepEqual([...justDone(p('done'), {now: 0, reduced: false})], []);   // already done on arrival: no pop
});

test('Week line: "Your matches arrive …" with a live countdown from the clock (no request)', () => {
  const week = {waiting: {next: {week: 1, day: 'Mon', hour: 12}}, clock: {day: 'Thu', hour: 8, mode: 'simulation'}};
  const line = weekLineText(week);
  assert.match(line, /^Your matches arrive .+ · in \d+ d( \d+ h)?$/);
  assert.equal(weekLineText(null), '');
  const src = readFileSync(new URL('../src/screens/home.js', import.meta.url), 'utf8');
  assert.match(src, /weekTimer = setTimeout\(tick, 60000/);
  assert.match(src, /if \(!el\) \{ weekTimer = null; return; \}/);   // ends when Home is left
});
