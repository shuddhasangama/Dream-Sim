// forms batch Part C at 320/375/414 px: on a confirmed date, "Add to calendar" gives an .ics with
// the title, time, venue and a reminder one hour before; "Directions" opens the venue in maps; and
// Settings › Notifications has the date and Guru reminder choices. Preview API only (patched).
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/forms/screens/';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  const plan = {id: 'plan:preview', lockin_id: 'lock-preview', datetime: '2026-12-05T19:30', meal: 'dinner', venue: 'Toit, Indiranagar', cuisine: 'Continental',
    budget_estimate: '₹1,500–2,500', bill_split: 'pay-your-own', status: 'confirmed', my_signed: true, partner_signed: true};
  return async (path, method, ...rest) => {
    if (method === 'GET' && path === '/api/v1/date-plans/plan:preview') return {status: 200, data: {data: plan, error: null}};
    const answer = await base(path, method, ...rest);
    if (method === 'GET' && path === '/api/v1/journey/status' && answer?.data?.data?.surfaces) {
      const j = answer.data.data;
      j.surfaces = j.surfaces.filter((s) => s.key !== 'plan').concat([{key: 'plan', eligible: true, api_available: true, request: {method: 'GET', path: '/api/v1/date-plans/plan:preview'}}]);
    }
    return answer;
  };
}`;

for (const width of [320, 375, 414]) {
  test.describe(`real life at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('a confirmed date: Add to calendar (.ics) and Directions', async ({page, context}) => {
      await page.route('**/src/preview.js', async (route) => {
        const response = await route.fetch();
        const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
        await route.fulfill({response, body: source + PATCH});
      });
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://plan'})));
      const add = page.getByRole('button', {name: 'Add to calendar'});
      await expect(add).toBeVisible();
      const directions = page.getByRole('button', {name: 'Directions'});
      for (const b of [add, directions]) { const box = await b.boundingBox(); expect(box.height).toBeGreaterThanOrEqual(44); expect(box.x + box.width).toBeLessThanOrEqual(width + 1); }
      const [download] = await Promise.all([page.waitForEvent('download'), add.click()]);
      expect(download.suggestedFilename()).toBe('dhashu-date.ics');
      const ics = await (await download.createReadStream()).toArray().then((chunks) => Buffer.concat(chunks).toString('utf8'));
      for (const line of ['SUMMARY:DhaShu date', 'DTSTART:20261205T193000', 'DTEND:20261205T213000', 'LOCATION:Toit\\, Indiranagar', 'TRIGGER:-PT1H']) expect(ics).toContain(line);
      await expect(page.locator('#date-action-note')).toHaveText('Calendar file downloaded.');
      const [popup] = await Promise.all([context.waitForEvent('page'), directions.click()]);
      expect(popup.url()).toContain('google.com/maps/search/?api=1&query=Toit%2C%20Indiranagar');
      await popup.close();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: `${SHOTS}date-actions-${width}.png`, fullPage: true});
    });

    test('Settings › Notifications: date reminders and Guru renewal reminders can be turned off', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://settings'})));
      const dates = page.locator('input[name="notify_dates"]');
      const guru = page.locator('input[name="notify_guru_billing"]');
      await expect(dates).toBeChecked();
      await expect(guru).toBeChecked();
      await expect(page.locator('#settings-notifications')).toContainText('one hour before a date');
      await guru.uncheck();
      await page.locator('#settings-notifications button[type=submit]').click();
      await expect(page.locator('#settings-notifications [role="status"]')).toHaveText('Saved.');
      await expect(guru).not.toBeChecked();
    });
  });
}
