// bgv-results "Payments polish" (owner, 2 Dec): Started · Paid times, totals chips (test and live apart, ₹ and
// Indian grouping), filters apply on change and stay in the address, one compact action row, Refund in full
// as an outline danger button, the receipt opens with the shared chevron, owner Print / PDF is audited, the
// member id links to the member page.
import {test, expect} from '@playwright/test';
import {openAdmin, go} from './fixtures/adminMock.js';

for (const width of [1280, 1024, 768]) {
  test.describe(`Payments at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('times, totals, filters, buttons, receipt, member link', async ({page}, info) => {
      const state = await openAdmin(page);
      await go(page, 'payments');
      const card = page.locator('.pay-card[data-payment="p1"]');
      await expect(card.locator('.pay-times')).toContainText(/^Started .* · Paid /);
      await expect(page.locator('.pay-card[data-payment="p2"] .pay-times')).not.toContainText('Paid');
      await expect(page.locator('.pay-total').first()).toContainText('Paid · Test');
      await expect(page.locator('.pay-total').first()).toContainText('₹1,999');
      await expect(page.getByRole('button', {name: 'Apply filters'})).toHaveCount(0);
      // One action row: info strip + Export CSV together, no gap above the filters.
      const row = await page.locator('.page-actions').boundingBox(); const form = await page.locator('form.filters').boundingBox();
      expect(form.y - (row.y + row.height)).toBeLessThan(24);
      await expect(page.locator('.page-actions')).toContainText('Export CSV');
      await expect(page.locator('.page-actions')).toContainText('Billing mode: Test');
      // Filters apply on change, kept in the address and on refresh.
      await page.locator('select[name="status"]').selectOption('paid');
      await expect(page).toHaveURL(/pstatus=paid/);
      await page.reload();
      await expect(page.locator('select[name="status"]')).toHaveValue('paid');
      expect(await page.locator('select[name="status"]').evaluate((s) => getComputedStyle(s).appearance)).toBe('none');
      // Buttons: refund is an outline danger button, View receipt is neutral.
      const refund = card.getByRole('button', {name: 'Refund in full'});
      expect(await refund.evaluate((b) => [b.className, getComputedStyle(b).backgroundColor])).toEqual(['danger-outline', 'rgb(255, 255, 255)']);
      const view = card.getByRole('button', {name: 'View receipt'});
      await view.click();
      await expect(view).toHaveAttribute('aria-expanded', 'true');
      await expect(card.locator('.receipt-panel')).toContainText('Payment receipt. Not a tax invoice.');
      await expect.poll(() => card.locator('.receipt-toggle .chev').evaluate((c) => getComputedStyle(c).transform)).not.toBe('none');
      await page.evaluate(() => { window.print = () => { window.__printed = true; }; });
      await card.getByRole('button', {name: 'Print / Download PDF'}).click();
      await expect.poll(() => page.evaluate(() => window.__printed)).toBe(true);
      await expect.poll(() => state.actions || []).toContain('printed');
      await view.click();
      await expect(view).toHaveAttribute('aria-expanded', 'false');
      await page.screenshot({path: info.outputPath(`payments-${width}.png`), fullPage: true});
      await card.getByRole('button', {name: 'Open member su_907ff5744d19'}).click();
      await expect(page.locator('#page-title')).toHaveText('Member su_907ff5744d19');
      expect(state.errors).toEqual([]);
    });
  });
}
