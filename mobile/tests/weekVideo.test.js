// round4-fixes-spec.md §7 — the explainer player: never autoplays, source is configurable.
// dec3 item 2 (owner, 3 Dec; behaviour replaced): the platform's native controls became the themed player
// (ui/videoPlayer.js). The same guarantees are asserted on it: controls are there, nothing autoplays or loops,
// nothing is preloaded before the player is in view (stricter than "metadata"), source/poster from config, escaped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { videoPlayerHtml } from '../src/screens/week.js';
import { CALENDAR_VIDEO } from '../src/config.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

test('the player has controls, does not autoplay, and preloads nothing before it is in view', () => {
  const html = videoPlayerHtml({ src: '/media/x.mp4', poster: '' }, safe);
  assert.match(html, /class="vp-controls" role="group" aria-label="Video controls"/);
  for (const label of ['Play', 'Seek', 'Mute', 'Full screen']) assert.match(html, new RegExp(`aria-label="${label}"`), label);
  assert.match(html, /<video[^>]*preload="none"/);
  assert.match(html, /<video[^>]*\bplaysinline\b/);
  assert.match(html, /<video[^>]*class="vp-video tw-video-player"/);
  assert.doesNotMatch(html, /<video[^>]*\ssrc=/);                // the source is attached only once in view
  assert.doesNotMatch(html, /autoplay/i);
  assert.doesNotMatch(html, /\bloop\b/);
  assert.doesNotMatch(html, /poster=|<img/);                       // no poster configured: the branded one
  assert.match(html, /vp-poster is-branded/);
});
test('the source and poster come from config, and are escaped', () => {
  const html = videoPlayerHtml({ src: '/v/"><script>.mp4', poster: '/p.jpg' }, safe);
  assert.match(html, /<img src="\/p\.jpg"/);
  assert.match(html, /data-src="\/v\/&quot;&gt;&lt;script&gt;\.mp4"/);
  assert.doesNotMatch(html, /<script>/);
  assert.equal(typeof CALENDAR_VIDEO.src, 'string');
  assert.ok(CALENDAR_VIDEO.src.length > 0);
});
