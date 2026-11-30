// one-loader: exactly one visible busy indicator; the old "Please wait…" line is gone.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {chooseIndicator, renderBar, SR_STATUS} from '../src/ui/busyIndicator.js';

const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');

test('one indicator, in priority order: pull > skeleton > pressed button > top bar', () => {
  assert.equal(chooseIndicator({busy: false, pullRefreshing: true, skeleton: true, buttonFound: true}), 'none');
  assert.equal(chooseIndicator({busy: true, pullRefreshing: true, skeleton: true, buttonFound: true}), 'pull');
  assert.equal(chooseIndicator({busy: true, skeleton: true, buttonFound: true}), 'skeleton');
  assert.equal(chooseIndicator({busy: true, inline: true, buttonFound: true}), 'inline');   // Guru's thinking dots
  assert.equal(chooseIndicator({busy: true, buttonFound: true}), 'button');
  assert.equal(chooseIndicator({busy: true}), 'bar');                       // never busy without a visible sign
});

test('the visible "Please wait…" line is gone; screen readers keep one hidden status', () => {
  const main = read('src/main.js');
  assert.doesNotMatch(main, /Please wait…/);
  assert.doesNotMatch(main, /class="loading"/);
  assert.match(SR_STATUS, /class="sr-only busy-status" role="status">Loading…</);
  assert.match(main, /if \(busy && !hasSkeleton\) root\.insertAdjacentHTML\('beforeend', SR_STATUS\)/);
  assert.match(main, /busyBar\.hidden = indicator !== 'bar'/);
  assert.match(renderBar(), /aria-hidden="true" hidden/);
  for (const css of ['src/style.css', 'src/ui.css']) assert.doesNotMatch(read(css), /^\.loading\{/m, css);
  assert.match(read('src/ui.css'), /@media \(prefers-reduced-motion:reduce\)\{\.busy-bar span\{animation:none/);
});
