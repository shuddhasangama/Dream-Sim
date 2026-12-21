// bgv-results "Scroll jump" (owner, phone test 2 Dec): the Verification screen scrolled back up by
// itself while the member read further down. Failing first on the unchanged code: the first background
// refresh re-rendered the screen, closed "View document details" and moved the page up 239-261 px
// (dev-reports/bgv-results/scroll-jump-failing-first.txt). A background refresh (15 s poll, the 5 s
// Verification poll, an app resume) must never move the page, focus or open sections, and a status
// change updates its chip where it is. 320 / 375 / 414 px with large text. Mocked status only.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: typeof o[path] === 'function' ? o[path]() : o[path], error: null}};
    return base(path, method, ...rest);
  };
}`;
const identity = {name: 'Test Member', dob: '1995-01-01', age: 31, age_as_of: '2026-11-30', document_address: 'Test address'};

async function start(page, overrides = true) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.clock.install();
  await page.addInitScript(({identity, overrides}) => {
    window.__tick = 0;
    if (!overrides) { window.__override = {}; return; }
    // A court result is still being fetched (so the screen keeps refreshing); on tick 2 it is done.
    window.__override = {
      '/api/v1/verification/digilocker': {enabled: true, environment: 'preproduction', consent_version: 'v3', consent_text: 'I agree.', provider_issue: {},
        session: {id: 's1', state: 'complete', identity, reference_photo_available: true}},
      '/api/v1/profile/liveness': {operation: 'liveness_secure', enabled: true, state: 'matched', reference_ready: true, message: 'Passed.'},
      '/api/v1/verification': () => ({employment_check_enabled: true, enabled: true, environment: 'preproduction', checks: {}, consent_text: 'c',
        bundle: {enabled: true, consented: true, pan_state: 'received', employment_identifier_available: true},
        results: [{id: 'r1', operation: 'individual_result', environment: 'preproduction', state: window.__tick >= 2 ? 'verified' : 'processing', message: 'Court record check'},
                  {id: 'r2', operation: 'fir_result', environment: 'preproduction', state: 'processing', message: 'FIR check'},
                  {id: 'r3', operation: 'current_employer', environment: 'preproduction', state: 'processing', message: 'Employment'}]}),
    };
  }, {identity, overrides});
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await page.addStyleTag({content: 'html{font-size:125%}'});          // large text
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
const y = (page) => page.evaluate(() => window.scrollY);
async function cycle(page, kind) {
  await page.evaluate(() => { window.__tick += 1; });
  if (kind === 'resume') await page.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); });
  await page.clock.runFor(15500);                                     // the 15 s poll (and the 5 s Verification poll)
  await page.waitForTimeout(200);
}

for (const width of [320, 375, 414]) {
  test.describe(`scroll stays put at ${width} px (large text)`, () => {
    test.use({viewport: {width, height: 700}});

    test('Verification: three background refreshes never move the page or close a section; the chip changes in place', async ({page}) => {
      await start(page);
      await link(page, 'dhashu://verify');
      const checks = page.locator('#verification-checks');
      await expect(checks).toBeVisible();
      await checks.evaluate((d) => { d.open = true; });                                      // verify-screen-reorg: the fold starts closed
      await page.locator('#verification-details').evaluate((d) => { d.open = true; });
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));   // reading the end of the screen
      const court = page.locator('.bgv-row', {has: page.locator('.bgv-label', {hasText: /^Criminal court$/})}).locator('.bgv-badge');
      await expect(court).toHaveText('Working…');
      const before = await y(page);
      const chipBefore = await court.evaluate((e) => e.getBoundingClientRect().top);
      expect(before).toBeGreaterThan(100);
      for (let i = 0; i < 3; i += 1) {
        await cycle(page, i === 2 ? 'resume' : 'poll');
        expect(Math.abs((await y(page)) - before), `cycle ${i + 1}`).toBeLessThanOrEqual(2);
        await expect(page.locator('#verification-details')).toHaveAttribute('open', '');
      }
      await expect(court).toHaveText('Done');                          // the status changed …
      expect(Math.abs((await court.evaluate((e) => e.getBoundingClientRect().top)) - chipBefore)).toBeLessThanOrEqual(2);   // … where it was
      await expect(page.locator('#verify-live')).toContainText('FIR check: searching…');
    });

    for (const [name, url] of [['Home', 'dhashu://home'], ['REACH', 'dhashu://reach'], ['Week', 'dhashu://week']]) {
      test(`${name}: background refresh and resume keep the scroll position`, async ({page}) => {
        await start(page, false);
        await link(page, url);
        await page.waitForTimeout(400);
        await page.evaluate(() => window.scrollTo(0, Math.min(400, document.documentElement.scrollHeight - innerHeight)));
        const before = await y(page);
        for (let i = 0; i < 3; i += 1) {
          await cycle(page, i === 1 ? 'resume' : 'poll');
          expect(Math.abs((await y(page)) - before), `${name} cycle ${i + 1}`).toBeLessThanOrEqual(2);
        }
      });
    }
  });
}
