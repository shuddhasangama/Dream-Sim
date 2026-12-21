// bgv-results 6 / 6b / 6c (owner, phone test 2 Dec): the Verification screen as one clear flow.
// - "You are here" header: current step, what to do, "Step N of 5", live line (aria-live).
// - Live face check and Your avatar rows: title left, status chip right, our chevron; no stray "+",
//   no centred text, no browser disclosure marker (computed style).
// - One primary button on the whole screen; dates "2 Dec 2026, 11:35 am" (IST).
// - Back from DigiLocker / the live face check by the return link: straight to Verification with
//   "Receiving your details…", then refreshed; a DigiLocker cancel says so.
// 320 / 375 / 414 px. Mocked status only; no provider is called. Screenshots to the test output
// folder and dev-reports/final-3/screens/.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/final-3/screens/';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'POST' && path.endsWith('/complete')) { (window.__posts = window.__posts || []).push(path); window.__tick = (window.__tick || 0) + 1; return {status: 200, data: {data: {state: 'retrieving'}, error: null}}; }
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: typeof o[path] === 'function' ? o[path]() : o[path], error: null}};
    return base(path, method, ...rest);
  };
}`;
const identity = {name: 'Test Member', dob: '1995-01-01', age: 31, age_as_of: '2026-11-30', document_address: 'Test address'};
const RECEIVED = '2026-12-02T06:05:31Z';                         // 11:35 am IST

async function open(page, mode) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript(({identity, mode, RECEIVED}) => {
    window.__tick = 0;
    const dl = (session) => ({enabled: true, environment: 'preproduction', consent_version: 'v3', consent_text: 'I agree to share.', provider_issue: {}, attempts_left: 4, daily_link_limit: 5, session});
    const face = (state) => ({operation: 'liveness_secure', enabled: true, state, reference_ready: true, session_id: 'f1', can_complete: state === 'awaiting_capture', message: state === 'matched' ? 'Liveness and Aadhaar face match passed.' : 'Ready for live capture.'});
    const results = [{id: 'r1', operation: 'individual_result', environment: 'preproduction', state: 'verified', message: 'Exact search completed: zero cases.', verified_at: RECEIVED},
                     {id: 'r2', operation: 'fir_result', environment: 'preproduction', state: 'outcome_unknown', message: 'x'},
                     {id: 'r3', operation: 'current_employer', environment: 'preproduction', state: 'not_confirmed', message: 'No employment records returned', received_at: RECEIVED}];
    const o = {};
    if (mode === 'digilocker') {
      o['/api/v1/verification/digilocker'] = () => dl(window.__tick ? {id: 's1', state: 'not_confirmed', consent_url: 'https://api.digitallocker.gov.in/x'} : {id: 's1', state: 'awaiting_consent', consent_url: 'https://api.digitallocker.gov.in/x'});
    } else {
      o['/api/v1/verification/digilocker'] = dl({id: 's1', state: 'complete', identity, reference_photo_available: true, field_verifications: {name: {received_at: RECEIVED}}});
      o['/api/v1/profile/liveness'] = () => face(mode === 'face' && !window.__tick ? 'awaiting_capture' : 'matched');
      o['/api/v1/verification'] = {employment_check_enabled: true, enabled: true, environment: 'preproduction', checks: {}, consent_text: 'c', results,
        bundle: {enabled: true, consented: true, pan_state: 'received', employment_identifier_available: true}};
    }
    window.__override = o;
  }, {identity, mode, RECEIVED});
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://verify'})));
  await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible();
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);

for (const width of [320, 375, 414]) {
  test.describe(`verification redesign at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('you-are-here header, rows laid out like DigiLocker, one primary, Indian dates', async ({page}) => {
      await open(page, 'done');
      const here = page.locator('.verify-here');
      await expect(here).toContainText(/Step \d of 5/);
      await expect(here.locator('.verify-here-step')).toContainText('Avatar');               // the member's turn now
      await expect(here.locator('.bgv-badge')).toHaveText('Your turn');
      // Face and avatar rows: title left, chip right, our chevron; no "+", no browser marker.
      for (const id of ['#verification-payment', '#verification-digilocker', '#verification-face', '#verification-avatar']) {
        const s = page.locator(`${id} > summary`);
        await expect(s).not.toContainText('+');
        const box = await s.evaluate((el) => {
          const t = el.querySelector('.verify-fold-title').getBoundingClientRect(), c = el.querySelector('.bgv-badge').getBoundingClientRect(), r = el.getBoundingClientRect();
          return {w: r.width, t: [t.left, t.right], c: [c.left, c.right], titleLeft: t.left - r.left, chipRight: r.right - c.right, chipAfterTitle: c.left >= t.left + 20, chipInRightHalf: c.left > r.left + r.width / 2 - 40, before: getComputedStyle(el, '::before').content, marker: getComputedStyle(el).listStyleType, align: getComputedStyle(el.querySelector('.verify-fold-title')).textAlign};
        });
        expect(box.titleLeft).toBeLessThan(12);                    // title starts at the left
        expect(box.chipAfterTitle, JSON.stringify(box)).toBe(true);   // chip sits after the title, on the right
        expect(box.chipRight).toBeLessThan(110);                   // only the 44 px chevron (+ padding) after it
        expect(['none', 'normal', '""']).toContain(box.before);   // no stray "+"
        expect(box.marker).toBe('none');
        expect(['left', 'start']).toContain(box.align);
      }
      // verify-screen-reorg: the finished steps (Payment, DigiLocker, Live face check) are one-line folds, collapsed
      for (const id of ['#verification-payment', '#verification-digilocker', '#verification-face']) await expect(page.locator(id)).not.toHaveAttribute('open', '');
      await expect(page.locator('#verification-avatar')).toHaveAttribute('open', '');                // the current step is the open card
      expect(await page.locator('main .primary:visible').count()).toBeLessThanOrEqual(1);    // one primary action
      // Background checks: plain words, team review instead of "contact support".
      const row = (label) => page.locator('.bgv-row', {has: page.locator('.bgv-label', {hasText: new RegExp('^' + label + '$')})});
      await expect(row('Criminal court').locator('.bgv-badge')).toHaveText('Done');
      await expect(row('Criminal court')).toContainText('Verified 2 Dec 2026, 11:35 am');
      await expect(row('FIR check').locator('.bgv-badge')).toHaveText('Waiting for our team');
      await expect(row('Employment record')).toContainText('No employment record was found. Our team reviews it');
      await expect(page.locator('.verify-flow')).not.toContainText(/\d{1,2}\/\d{1,2}\/\d{4}|AM|PM|Contact support so we can help/);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      const targets = await page.locator('main button:visible, main summary:visible').evaluateAll((els) => els.map((e) => e.getBoundingClientRect().height));
      for (const h of targets) expect(h).toBeGreaterThanOrEqual(43.5);
      await page.screenshot({path: `${SHOTS}verification-after-${width}.png`, fullPage: true});
    });

    test('back from the live face check: Receiving, then refreshed once', async ({page}) => {
      await open(page, 'face');
      await expect(page.locator('.verify-here .verify-here-step')).toContainText('Live face check');
      await link(page, 'dhashu://verify/face');
      await expect(page.locator('.verify-here .verify-here-step')).toContainText('Avatar');
      expect(await page.evaluate(() => window.__posts)).toEqual(['/api/v1/profile/liveness/complete']);
      await expect(page.locator('.verify-step[data-step="face"]')).toContainText('Done');
    });

    test('back from DigiLocker after Cancel says so, with one Try again', async ({page}) => {
      await open(page, 'digilocker');
      await link(page, 'dhashu://verify/digilocker');
      await expect(page.locator('#verify-live')).toHaveText('You cancelled DigiLocker. Try again when ready.');
      await expect(page.locator('.verify-step[data-step="digilocker"]')).toContainText('Needs attention');
      expect(await page.evaluate(() => window.__posts)).toEqual(['/api/v1/verification/digilocker/sessions/s1/complete']);
      await page.screenshot({path: `${SHOTS}verification-digilocker-cancelled-${width}.png`, fullPage: true});
    });
  });
}

test.describe('reduced motion', () => {
  test.use({viewport: {width: 375, height: 800}, reducedMotion: 'reduce'});
  test('nothing pulses, spins or draws', async ({page}) => {
    await open(page, 'done');
    const names = await page.locator('.verify-flow .bgv-badge, .verify-flow .verify-step-num, .verify-here').evaluateAll((els) => els.map((e) => getComputedStyle(e).animationName));
    for (const n of names) expect(n).toBe('none');
  });
});
