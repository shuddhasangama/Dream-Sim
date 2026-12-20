// Ramya tasks (app side): bug-zero, bug-vision, bug-chem, perf-static.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Session} from '../src/session.js';
import {missingForPlan, render as renderSignupVision} from '../src/signupVision.js';
import {sameOriginTransport} from '../src/localTransport.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');

// ── bug-zero ─────────────────────────────────────────────────────────────
test('REACH shows the server reason and one-tap fixes instead of a bare zero', () => {
  const src = read('src/screens/reach.js');
  assert.match(src, /const zero=data\.zero_reason;/);
  assert.match(src, /data-zero-reason="\$\{safe\(zero\.code\)\}"/);
  assert.match(src, /data-zero-fix="\$\{safe\(f\.action\)\}"/);
  // Fixes go to real places: verification, Stats, or the filter sheet.
  assert.match(src, /action === 'finish_verification'\) \{ ctx\.navigateTo\?\.\('verify'\)/);
  assert.match(src, /action === 'complete_profile'\) \{ ctx\.navigateTo\?\.\('stats'\)/);
  assert.match(src, /sheetKey = unit \? unit\.chipKey/);
});

// ── bug-vision ───────────────────────────────────────────────────────────
test('Vision names exactly what is missing and never asks for something hidden', () => {
  assert.equal(missingForPlan(null), 'Choose your Twogether plan to continue.');
  assert.equal(missingForPlan({plan: 'custom', pillars: {Intimacy: ['Physical']}}), 'Add at least one pillar: Kids, Cohabitate or Travel.');
  assert.equal(missingForPlan({plan: 'custom', pillars: {Kids: []}}), null);   // Emotional optional on Custom
  assert.equal(missingForPlan({plan: 'custom', pillars: {Intimacy: ['Physical'], 'Travel together': []}}), null);
  for (const choices of [['Emotional','Physical'],['Physical']]) {
    assert.match(missingForPlan({plan:'explore',pillars:{Intimacy:choices,'Travel together':[]}}),/Select your plan again/);
  }
  assert.equal(missingForPlan({plan:'explore',pillars:{Intimacy:['Emotional'],'Travel together':[]}}),null);
});

test('Custom shows a hint when no pillar is on yet, and its Emotional box is a real checkbox', () => {
  const data = {signup_presets: [{key: 'custom'}], signup_pillar_options: {Intimacy: ['Emotional', 'Physical']},
    _signupVision: {plan: 'custom', pillars: {Intimacy: []}, custom_pillars: []}};
  assert.match(renderSignupVision({data, safe}), /data-vision-needs/);
  const css = read('src/brand-review.css');
  assert.match(css, /label:has\(input:checked\):before/);
  assert.doesNotMatch(css, /label:has\(input\[value=Emotional\]\):before/);
});

// ── bug-chem ─────────────────────────────────────────────────────────────
test('Home Chemistry tiles say the answer in words, not its id', () => {
  const src = read('src/screens/home.js');
  assert.match(src, /const words = Object\.fromEntries\(\(f\.data\.buckets \|\| \[\]\)\.map\(\(b\) => \[b\[0\], b\[2\]\]\)\);/);
});

// ── perf-static ──────────────────────────────────────────────────────────
function catalogServer() {
  const calls = [];
  let version = 1;
  const send = async (path, method, body, token, extra = {}) => {
    calls.push({path, extra, token});
    const etag = `"v${version}"`;
    if (extra['If-None-Match'] === etag) return {status: 304, data: null, headers: {ETag: etag}};
    return {status: 200, data: {data: {cities: ['v' + version]}, error: null}, headers: {etag}};
  };
  return {send, calls, bump: () => { version += 1; }};
}

test('catalog lists are cached in memory, revalidated with the ETag, and refreshed when they change', async () => {
  let clock = 0;
  const server = catalogServer();
  const vault = {read: async () => null, write: async () => {}, clear: async () => {}};
  const session = new Session(server.send, vault, () => clock);
  assert.deepEqual(await session.catalog('signup-options'), {cities: ['v1']});
  assert.deepEqual(await session.catalog('signup-options'), {cities: ['v1']});
  assert.equal(server.calls.length, 1);                     // fresh copy: no request
  clock = 61000;
  assert.deepEqual(await session.catalog('signup-options'), {cities: ['v1']});
  assert.equal(server.calls.at(-1).extra['If-None-Match'], '"v1"');   // revalidated, 304
  assert.equal(server.calls.length, 2);
  server.bump(); clock = 130000;
  assert.deepEqual(await session.catalog('signup-options'), {cities: ['v2']});   // changed list
  assert.equal(server.calls.every((c) => c.token === undefined), true);         // never sends a token
});

test('catalog falls back to the last good copy offline and refuses odd names', async () => {
  let clock = 0, offline = false;
  const server = catalogServer();
  const send = async (...args) => { if (offline) throw new Error('offline'); return server.send(...args); };
  const session = new Session(send, {read: async () => null, write: async () => {}, clear: async () => {}}, () => clock);
  await session.catalog('profile-choices');
  offline = true; clock = 999999;
  assert.deepEqual(await session.catalog('profile-choices'), {cities: ['v1']});
  await assert.rejects(session.catalog('booking-markets'), /Connection unavailable/);
  await assert.rejects(session.catalog('../me'), /Invalid list/);
});

test('the same-origin transport forwards If-None-Match and returns the ETag', async () => {
  let seen;
  const send = sameOriginTransport(async (path, init) => { seen = init; return {status: 304, headers: {get: (h) => (h === 'ETag' ? '"x"' : null)}, json: async () => { throw new Error('no body'); }}; });
  const result = await send('/api/v1/catalog/signup-options', 'GET', undefined, undefined, {'If-None-Match': '"x"'});
  assert.equal(seen.headers['If-None-Match'], '"x"');
  assert.deepEqual(result, {status: 304, data: null, headers: {ETag: '"x"'}});
});

test('signup reads the shared lists from the cached catalog, its progress from the lite state', () => {
  const src = read('src/signup.js');
  assert.match(src, /session\.get\('\/api\/v1\/signup\/state\/lite'\),options:await session\.catalog\('signup-options'\)/);
});

// ── vis-colours / vis-fonts ──────────────────────────────────────────────
test('brand colours are CSS variables and buttons use DM Sans', () => {
  const style = read('src/style.css');
  assert.match(style, /--brand-warm-white:#FCFBF9;--brand-charcoal:#25211F;--brand-terracotta:#9E4F35;--brand-clay:#F3DFD5;/);
  const review = read('src/brand-review.css');
  assert.doesNotMatch(review, /#(9E4F35|25211F|FCFBF9|F3DFD5)\b/i);
  assert.match(review, /label,input,select,textarea,button,\.text-button,\.navlink\{font-family:var\(--font-display\)\}/);
  assert.match(review, /--font-heading:'Newsreader'/);
});
