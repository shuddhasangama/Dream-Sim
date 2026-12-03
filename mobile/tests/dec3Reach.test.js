// dec3 batch (REACH): the count rule stays (verified members only once you are verified; everyone while
// you explore before verification). One plain line now says so, and the big number is the server's own count.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, VERIFIED_LINE, UNVERIFIED_LINE} from '../src/screens/reach.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const data = (over = {}) => ({counts: {mutual_open: 7, fits_user_filters: 12}, sliders: [], filters: [], choices: [], ignored_count: 0, ...over});

test('a verified member is told only verified members are shown, and the number is the server count', () => {
  const html = render({data: data({counting_unverified: false}), safe});
  assert.ok(html.includes(VERIFIED_LINE));
  assert.ok(!html.includes(UNVERIFIED_LINE));
  assert.match(html, /class="reach-count" data-count="7"[^>]*>7</);
  assert.match(html, /12 fit your filters/);
});

test('before verification the line says unverified members are included', () => {
  const html = render({data: data({counting_unverified: true}), safe});
  assert.ok(html.includes(UNVERIFIED_LINE));
  assert.ok(!html.includes(VERIFIED_LINE));
});

test('the count and the line move together for any number', () => {
  for (const n of [0, 1, 42]) {
    const html = render({data: data({counts: {mutual_open: n, fits_user_filters: n}}), safe});
    assert.match(html, new RegExp(`data-count="${n}"[^>]*>${n}<`));
  }
});
