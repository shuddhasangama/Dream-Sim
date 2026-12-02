// next-fixes item 10 (owner, 2 Dec): background auto-refresh must be invisible. (1) The in-place patch
// (src/ui/quietPaint.js) in a real DOM: an unchanged refresh makes zero DOM mutations; a changed value updates
// only its own node (the same node, nothing re-created) with a short fade; the member's own state (an opened
// section, typed text) is kept; a structural change asks for a full paint. (2) The app: Verification, Week and
// REACH scrolled down, three background refreshes, then the scroll position, the top cards' boxes, no skeleton,
// no flash/transition class and (for unchanged data) not one node removed from the page. Mocked status only.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test.describe('quietPaint in a real DOM', () => {
  test('unchanged: no mutation; changed: only that node, same node, fades; local state kept; structure: full', async ({page}) => {
    await page.goto('/');
    const out = await page.evaluate(async () => {
      const {quietPaint, FADE_CLASS} = await import('/src/ui/quietPaint.js');
      const html = (status, extra = '') => `<main><section class="card" id="court"><h2>Court record</h2><p class="chip">${status}</p></section>`
        + `<details id="more"><summary>More</summary><p>Details</p></details><label>Note <input name="note" value=""></label>${extra}</main>`;
      const root = document.createElement('div'); document.body.append(root);
      const prev = html('Working…'); root.innerHTML = prev;
      root.querySelector('#more').open = true;                                  // the member opened a section
      root.querySelector('input').value = 'typed by the member';               // and typed
      const chip = root.querySelector('.chip'), title = root.querySelector('h2');
      const log = []; const mo = new MutationObserver((m) => log.push(...m)); mo.observe(root, {subtree: true, childList: true, attributes: true, characterData: true});
      const same = quietPaint(root, prev, prev); await Promise.resolve(); const sameMutations = log.length;
      const patched = quietPaint(root, html('Done'), prev); await new Promise((r) => setTimeout(r, 0));
      const records = log.slice(sameMutations);
      const result = {same, sameMutations, patched,
        sameChip: root.querySelector('.chip') === chip, sameTitle: root.querySelector('h2') === title, chipText: chip.textContent,
        removed: records.reduce((n, r) => n + r.removedNodes.length, 0), added: records.reduce((n, r) => n + r.addedNodes.length, 0),
        targets: [...new Set(records.map((r) => (r.target.nodeType === 3 ? r.target.parentElement : r.target).className || r.target.nodeName))],
        faded: chip.classList.contains(FADE_CLASS), open: root.querySelector('#more').open, typed: root.querySelector('input').value,
        structural: quietPaint(root, html('Done', '<p>New card</p>'), html('Done'))};
      const r2 = document.createElement('div'); document.body.append(r2); r2.innerHTML = prev;
      quietPaint(r2, html('Done'), prev, {reducedMotion: true});
      result.reducedFade = r2.querySelector('.chip').classList.contains(FADE_CLASS);
      mo.disconnect();
      return result;
    });
    expect(out.same).toBe('same');
    expect(out.sameMutations).toBe(0);                    // unchanged refresh: the DOM is not touched
    expect(out.patched).toBe('patched');
    expect(out.chipText).toBe('Done');
    expect(out.sameChip && out.sameTitle).toBe(true);     // the same nodes, updated in place
    expect(out.removed).toBe(0); expect(out.added).toBe(0);
    expect(out.targets.every((t) => /chip/.test(t))).toBe(true);   // only the changed node (its text + fade class)
    expect(out.faded).toBe(true);
    expect(out.open).toBe(true);                          // the opened section stays open
    expect(out.typed).toBe('typed by the member');        // typed text kept
    expect(out.structural).toBe('full');
    expect(out.reducedFade).toBe(false);                  // reduced motion: no fade
  });
});

const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: typeof o[path] === 'function' ? o[path]() : o[path], error: null}};
    const r = await base(path, method, ...rest);
    const shape = (window.__shape || {})[path];
    if (method === 'GET' && shape && r?.data?.data) r.data.data = shape(r.data.data);
    return r;
  };
}`;
const identity = {name: 'Test Member', dob: '1995-01-01', age: 31, age_as_of: '2026-11-30', document_address: 'Test address'};
async function start(page, verifying) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.clock.install();
  await page.addInitScript(({identity, verifying}) => {
    window.__override = verifying ? {
      '/api/v1/verification/digilocker': {enabled: true, environment: 'preproduction', consent_version: 'v3', consent_text: 'I agree.', provider_issue: {},
        session: {id: 's1', state: 'complete', identity, reference_photo_available: true}},
      '/api/v1/profile/liveness': {operation: 'liveness_secure', enabled: true, state: 'matched', reference_ready: true, message: 'Passed.'},
      '/api/v1/verification': {enabled: true, environment: 'preproduction', checks: {}, consent_text: 'c',
        bundle: {enabled: true, consented: true, pan_state: 'received', employment_identifier_available: true},
        results: [{id: 'r1', operation: 'individual_result', environment: 'preproduction', state: 'processing', message: 'Court record check'},
                  {id: 'r2', operation: 'fir_result', environment: 'preproduction', state: 'processing', message: 'FIR check'}]},
    } : {};
    // Each background refresh sees a journey that moved on (progressKey differs), so the current screen really is
    // reloaded and rendered again in the background, with the same content: the case that used to rebuild it.
    window.__poll = 0;
    window.__shape = {'/api/v1/journey/status': (d) => ({...d, clock: {...(d.clock || {}), poll: window.__poll}})};
  }, {identity, verifying});
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await page.addStyleTag({content: 'html{font-size:130%}'});
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
const boxes = (page) => page.evaluate(() => [...document.querySelectorAll('main .card, main .p-card')].slice(0, 4).map((e) => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.height)]; }));

for (const [name, url, verifying] of [['Verification', 'dhashu://verify', true], ['Week', 'dhashu://week', false], ['REACH', 'dhashu://reach', false]]) {
  test.describe(`${name}: three background refreshes are invisible`, () => {
    test.use({viewport: {width: 360, height: 700}});
    test('scroll, top cards, no skeleton, no flash, no rebuilt nodes', async ({page}) => {
      await start(page, verifying);
      await link(page, url);
      await page.waitForTimeout(500);
      await page.evaluate(() => window.scrollTo(0, Math.min(500, document.documentElement.scrollHeight - innerHeight)));
      await page.waitForTimeout(100);
      const before = await page.evaluate(() => window.scrollY), cardsBefore = await boxes(page);
      expect(cardsBefore.length).toBeGreaterThan(0);
      await page.evaluate(() => {
        window.__seen = {skeleton: 0, flash: 0, removed: 0};
        const flash = /\b(screen-fade|screen-push|screen-pop|bg-updated)\b/;
        new MutationObserver((records) => {
          for (const r of records) {
            window.__seen.removed += [...r.removedNodes].filter((n) => n.nodeType === 1).length;
            for (const n of r.addedNodes) if (n.nodeType === 1 && (n.matches?.('[data-skeleton]') || n.querySelector?.('[data-skeleton]'))) window.__seen.skeleton += 1;
            if (r.type === 'attributes' && flash.test(r.target.className || '')) window.__seen.flash += 1;
          }
        }).observe(document.querySelector('#app'), {subtree: true, childList: true, attributes: true, attributeFilter: ['class']});
      });
      for (let i = 0; i < 3; i += 1) {
        await page.evaluate(() => { window.__poll += 1; window.dispatchEvent(new CustomEvent('dhashu:verify-poll')); });   // a background refresh
        await page.clock.runFor(16000);                                                            // plus the timed polls
        await page.waitForTimeout(200);
        expect(Math.abs((await page.evaluate(() => window.scrollY)) - before), `refresh ${i + 1}`).toBeLessThanOrEqual(1);
      }
      expect(await boxes(page)).toEqual(cardsBefore);
      await expect(page.locator('[data-skeleton]')).toHaveCount(0);
      const seen = await page.evaluate(() => window.__seen);
      expect(seen.skeleton).toBe(0);
      expect(seen.flash).toBe(0);
      expect(seen.removed).toBe(0);                                                                // nothing re-created
    });
  });
}
