// bgv-results "Marketing polish" (owner, 2 Dec 12:13): two sections (App sign-ups / Website waitlist) with one-line
// explanations, en-IN day labels (IST), "5 registrations · 4 people (1 duplicate)", the test entry apart,
// summary cards, charts with their tables under "Show table", "Members who paid" linking to Payments, the
// integrations checklist, filters kept in the address, Export CSV, and no pager for one page.
import {test, expect} from '@playwright/test';
import {openAdmin, go, BAD_TEXT} from './fixtures/adminMock.js';

for (const width of [1280, 1024, 768]) {
  test.describe(`Marketing at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('sections, counts, charts, filters, export', async ({page}, info) => {
      test.setTimeout(60000);
      const state = await openAdmin(page);
      await go(page, 'marketing');
      await expect(page.locator('#app-signups h2')).toHaveText('App sign-ups (accounts)');
      await expect(page.locator('#website-waitlist h2')).toHaveText('Website waitlist (interest)');
      await expect(page.locator('#website-waitlist')).toContainText('5 registrations · 4 people (1 duplicate)');
      await expect(page.locator('#website-waitlist')).toContainText('1 test entry not counted');
      await expect(page.locator('#app-signups .hbars')).toContainText('City not chosen yet');
      await expect(page.locator('#app-signups .hbars li').first()).toContainText('Bangalore');
      await expect(page.locator('#app-signups .daybars-axis')).toContainText('30 Nov 2026');
      await expect(page.locator('#app-signups .daybars-axis')).toContainText('2 Dec 2026');
      await expect(page.locator('#app-signups h3').first()).toHaveText('By day (IST)');
      const table = page.locator('#app-signups details.show-table').first();
      expect(await table.evaluate((d) => d.open)).toBe(false);
      await table.locator('summary').click();
      await expect(table.locator('table')).toContainText('Bangalore');
      await expect(page.locator('.mkt-paid')).toContainText('Test 1 · Live 0');
      await expect(page.locator('.checklist')).toContainText('Needs Play Console and App Store access.');
      await expect(page.locator('.checklist .chip').first()).toHaveText('Not connected');
      await expect(page.locator('#pagination')).toBeHidden();                          // one page: no pager
      const text = await page.locator('main').innerText();
      expect(text).not.toMatch(BAD_TEXT);                                               // no ISO dates
      await page.locator('select[name="mkt_days"]').selectOption('30');
      await expect(page).toHaveURL(/mdays=30/);
      await expect.poll(() => state.requests.some((r) => r.includes('/api/reports/marketing') && r.includes('days=30'))).toBe(true);
      await page.reload();
      await expect(page.locator('select[name="mkt_days"]')).toHaveValue('30');
      await page.getByRole('button', {name: 'Export CSV'}).click();
      await expect.poll(() => state.requests.some((r) => r.startsWith('GET /api/export/marketing?days=30'))).toBe(true);
      await page.screenshot({path: info.outputPath(`marketing-${width}.png`), fullPage: true});
      await page.locator('.mkt-paid').click();
      await expect(page.locator('#page-title')).toHaveText('Payments');
      await expect(page).toHaveURL(/pmode=test/);
      expect(state.errors).toEqual([]);
    });
  });
}
