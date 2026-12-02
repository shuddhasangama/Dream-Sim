// quick-fixes bugs 1-3 (owner, 2 Dec admin test) at 1280 / 1024 / 768 px:
// 1. no upside-down copy of "View receipt" (busyButton wrote the label into the rotated chevron span);
// 2. "Open as a page" and "Print / Download PDF" sit in one clean row, never on top of each other;
// 3. reason boxes: optional, prefilled default, live counter up to 1,000, a short reason works, and a server
//    error shows under the box (role="alert") instead of Confirm silently doing nothing.
import {test, expect} from '@playwright/test';
import {openAdmin, go} from './fixtures/adminMock.js';

const overlap = (a, b) => !(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y);

for (const width of [1280, 1024, 768]) {
  test.describe(`admin quick fixes at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('receipt: one upright "View receipt" label, and a clean action row', async ({page}) => {
      const state = await openAdmin(page);
      await go(page, 'payments');
      const view = page.locator('.receipt-toggle').first();
      await view.click();
      const panel = page.locator('.receipt-panel').first();
      await expect(panel).toBeVisible();
      await expect(view).toHaveAttribute('aria-expanded', 'true');
      // Bug 1: the rotated chevron holds no text, and the button says "View receipt" exactly once.
      expect(await view.locator('.chev').evaluate((e) => e.textContent)).toBe('');
      expect((await view.textContent()).trim()).toBe('View receipt');
      expect(await page.locator('#report').evaluate((r) => [...r.querySelectorAll('*')].filter((e) => e.childElementCount === 0 && e.textContent.includes('View receipt')).length)).toBeLessThanOrEqual(1);
      // Bug 2: the two receipt actions do not overlap, are 44 px tall and stay inside the panel.
      const open = await panel.getByRole('button', {name: 'Open as a page'}).boundingBox();
      const print = await panel.getByRole('button', {name: 'Print / Download PDF'}).boundingBox();
      const box = await panel.boundingBox();
      expect(overlap(open, print)).toBe(false);
      for (const b of [open, print]) { expect(b.height).toBeGreaterThanOrEqual(44); expect(b.x + b.width).toBeLessThanOrEqual(box.x + box.width + 1); }
      expect(state.errors).toEqual([]);
    });

    test('reason box: default prefilled, counter, short reason accepted, server error shown under the box', async ({page}) => {
      const state = await openAdmin(page);
      await go(page, 'checks');
      const recheck = page.getByRole('button', {name: 'Re-check result'}).first();
      await recheck.click();
      const reason = page.locator('.reason-confirm textarea').first();
      await expect(reason).toHaveValue('Re-check: collect the existing result');
      await expect(page.locator('.reason-confirm .reason-count').first()).toHaveText('37 / 1,000');
      await expect(reason).toHaveAttribute('maxlength', '1000');
      // A server problem is shown right under the box, and Confirm is usable again.
      await page.route('**/api/verification/recheck', (r) => r.fulfill({status: 409, json: {error: 'This result is not waiting for a re-check any more. Refresh.'}}));
      await reason.fill('ok');                                                   // no minimum any more
      const confirm = page.locator('.reason-confirm').first().getByRole('button', {name: 'Confirm'});
      await confirm.click();
      const alert = page.locator('.reason-confirm [role="alert"]').first();
      await expect(alert).toHaveText('This result is not waiting for a re-check any more. Refresh.');
      await expect(confirm).toBeEnabled();
      // With the server happy again, the short reason is sent as typed.
      await page.unroute('**/api/verification/recheck');
      await confirm.click();
      await expect(page.locator('.reason-confirm')).toHaveCount(0);
      expect(state.actions).toContain('recheck');
      expect(state.errors).toEqual([]);
    });
  });
}
