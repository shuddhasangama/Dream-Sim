// speed-verify Part B/C: what a member sees for each verification outcome, at 320/375/414 px.
// The preview API is patched per test with the server's own answer shapes (no provider is
// ever called). Checks: the right catalogue message, the right next step (retry only after
// the cooldown), the support route where there is no retry, step progress, the note before
// the camera, and that nothing overflows or hides a button.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const UIDAI = 'Aadhaar could not be verified right now. This can happen in test mode or when UIDAI is busy. Please try again later.';
const PAUSED = 'Verification is temporarily unavailable. Please try again later.';
const RESTORED = 'The service is available again. You can start a new DigiLocker link.';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: o[path], error: null}};
    return base(path, method, ...rest);
  };
}`;
const LATER = new Date(Date.now() + 25 * 60000).toISOString();
const identity = {name: 'Test Member', dob: '1995-01-01', age: 31, age_as_of: '2026-11-30', document_address: 'Test address'};
const dl = (session, extra = {}) => ({enabled: true, environment: 'preproduction', consent_version: 'v3', consent_text: 'I agree to share.', cooldown_minutes: 30, provider_issue: {}, session, ...extra});
const face = (state, extra = {}) => ({operation: 'liveness_secure', enabled: true, state, reference_ready: true, message: {not_started: 'Ready for live capture.', not_matched: 'One or more face checks did not pass.'}[state] || 'Working.', ...extra});

const CASES = [
  {name: 'UIDAI failure during the cooldown', digilocker: dl({id: 's1', state: 'unavailable', error_code: 'uidai_unavailable', message: UIDAI, cooling_down: true, cooldown_until: LATER, can_restart: false, recovery_required: false}),
    expect: async (page) => {
      await expect(page.getByText(UIDAI)).toBeVisible();
      await expect(page.getByText(/Cooldown ends: .* You can start again after that time\./)).toBeVisible();
      await expect(page.locator('#digilocker-start')).toHaveCount(0);           // no new link before the cooldown ends
    }},
  {name: 'UIDAI failure after the cooldown', digilocker: dl({id: 's1', state: 'unavailable', error_code: 'uidai_unavailable', message: UIDAI, cooling_down: false, can_restart: true}),
    expect: async (page) => {
      await expect(page.getByText(UIDAI)).toBeVisible();
      await expect(page.locator('#digilocker-start button[type="submit"]')).toBeVisible();
    }},
  {name: 'consent not confirmed (cancelled at DigiLocker)', digilocker: dl({id: 's1', state: 'not_confirmed', cooling_down: true, cooldown_until: LATER, can_restart: false}),
    expect: async (page) => {
      await expect(page.getByText(/does not mean your identity failed/)).toBeVisible();
      await expect(page.getByText(/Cooldown ends/)).toBeVisible();
    }},
  {name: 'expired link', digilocker: dl({id: 's1', state: 'expired'}),
    expect: async (page) => {
      await expect(page.getByText('Your consent link has expired')).toBeVisible();
      await expect(page.locator('#digilocker-start button[type="submit"]')).toHaveText('Create DigiLocker link');
    }},
  {name: 'timeout / outcome unknown', digilocker: dl({id: 's1', state: 'outcome_unknown', recovery_required: true}),
    expect: async (page) => {
      await expect(page.getByText(/interrupted\. Your progress is saved/)).toBeVisible();
      await expect(page.getByRole('link', {name: 'hello@dhashu.com'})).toBeVisible();
      await expect(page.locator('#digilocker-start')).toHaveCount(0);           // never a blind retry
    }},
  {name: 'provider paused', digilocker: dl(null, {provider_issue: {error_code: 'authentication_failed', provider_paused: true, user_message: 'Verification is temporarily unavailable. Please try again later.'}}),
    expect: async (page) => {
      await expect(page.getByText('Verification is temporarily unavailable. Please try again later.')).toBeVisible();
    }},
  // digilocker-stuck (2 Dec): a session refused by Signzy (authentication_failed) while a pause was active.
  {name: 'Signzy refusal while the pause is still active', digilocker: dl({id: 's1', state: 'unavailable', error_code: 'authentication_failed', message: PAUSED, cooling_down: false, can_restart: false, service_restored: false},
      {provider_issue: {error_code: 'authentication_failed', provider_paused: true, user_message: PAUSED}}),
    expect: async (page) => {
      await expect(page.getByText(PAUSED).first()).toBeVisible();
      await expect(page.locator('#digilocker-start')).toHaveCount(0);           // still blocked while paused
      await expect(page.getByText(RESTORED)).toHaveCount(0);
    }},
  {name: 'Signzy refusal after the pause was resolved', digilocker: dl({id: 's1', state: 'unavailable', message: RESTORED, cooling_down: false, can_restart: true, service_restored: true}),
    expect: async (page) => {
      await expect(page.getByText(RESTORED)).toBeVisible();
      await expect(page.locator('#digilocker-start button[type="submit"]')).toHaveText('Try again');
      await expect(page.getByText(PAUSED)).toHaveCount(0);                       // the old pause text is gone
    }},
  {name: 'service not open', digilocker: {enabled: false},
    expect: async (page) => {
      await expect(page.getByText(/Aadhaar verification is not open yet/)).toBeVisible();
    }},
  {name: 'face check did not pass', digilocker: dl({id: 's1', state: 'complete', identity, reference_photo_available: true}), face: face('not_matched'),
    expect: async (page) => {
      await page.locator('#verification-face summary').click().catch(() => {});
      await expect(page.locator('#verification-face')).toContainText('This does not mean your identity failed');
    }},
  {name: 'before the camera', digilocker: dl({id: 's1', state: 'complete', identity, reference_photo_available: true}), face: face('not_started'),
    expect: async (page) => {
      const fold = page.locator('#verification-face');
      if (!(await fold.evaluate((d) => d.open))) await fold.locator('summary').click();
      await expect(fold.locator('.before-camera')).toContainText('Before the camera opens');
    }},
];

for (const width of [320, 375, 414]) {
  test.describe(`verification at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});
    for (const c of CASES) {
      test(c.name, async ({page}) => {
        await page.route('**/src/preview.js', async (route) => {
          const response = await route.fetch();
          const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
          await route.fulfill({response, body: source + PATCH});
        });
        await page.addInitScript(({digilocker, face}) => {
          window.__override = {'/api/v1/verification/digilocker': digilocker};
          if (face) { window.__override['/api/v1/profile/liveness'] = face; }
        }, {digilocker: c.digilocker, face: c.face || null});
        await page.goto('/');
        await signInMember(page);
        await expect(page.locator('[data-ring]').first()).toBeVisible();
        await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://verify'})));
        await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible();
        await expect(page.locator('.verify-progress[role="progressbar"]')).toBeVisible();   // Part C: step progress
        await expect(page.getByText(/\d of \d steps done/)).toBeVisible();
        await c.expect(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        const buttons = await page.locator('main button:visible').evaluateAll((els) => els.map((b) => { const r = b.getBoundingClientRect(); return {l: r.left, r: r.right, h: r.height}; }));
        for (const b of buttons) { expect(b.l).toBeGreaterThanOrEqual(0); expect(b.r).toBeLessThanOrEqual(width + 1); }
        await expect(page.locator('main.container')).not.toContainText(/Transaction failed|stack|Traceback|undefined|\[object Object\]/);
      });
    }
  });
}
