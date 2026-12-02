// Admin Back (owner, 2 Dec): one shared "Back to <where you came from>" on every view that is not a sidebar
// page. It returns to the exact previous view (search, filters, page and scroll), or from a direct link to
// the parent list; browser Back / Alt+Left work the same; an open confirm closes first (Back and Escape).
import {test, expect} from '@playwright/test';
import {openAdmin, go} from './fixtures/adminMock.js';

const back = (page) => page.locator('#back-control');

for (const width of [1280, 1024, 768]) {
  test.describe(`Back at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('Users search, page 2 and scroll -> member -> Back restores all three', async ({page}) => {
      await openAdmin(page);
      await go(page, 'users');
      await expect(back(page)).toHaveCount(0);                                   // a sidebar page: no Back
      await page.locator('#user-search').fill('found');
      await page.locator('#search-form').evaluate((f) => f.requestSubmit());
      await expect(page).toHaveURL(/q=found/);
      await page.getByRole('button', {name: 'Next'}).click();
      await expect(page).toHaveURL(/p=2/);
      await page.evaluate(() => scrollTo(0, 700));
      const y = await page.evaluate(() => scrollY);
      await page.getByRole('button', {name: 'su_found30'}).click();
      await expect(back(page)).toHaveText('Back to Users');
      if (width >= 1024) await expect(page.locator('.crumbs')).toContainText('Users');
      await back(page).click();
      await expect(page).toHaveURL(/q=found.*p=2|p=2.*q=found/);
      await expect(page.locator('#user-search')).toHaveValue('found');
      await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(y - 5);
      await expect(page.locator('#page-title')).toBeFocused();
    });

    test('Overview number -> filtered Users -> Back to Overview; funnel step -> Back', async ({page}) => {
      await openAdmin(page);
      await page.getByRole('button', {name: 'View Enabled accounts'}).click();
      await expect(back(page)).toHaveText('Back to Overview');
      await back(page).click();
      await expect(page.locator('#page-title')).toHaveText('Overview');
      await expect(back(page)).toHaveCount(0);
      await page.locator('.funnel li').nth(4).getByRole('button').click();
      await expect(back(page)).toHaveText('Back to Overview');
      await page.keyboard.press('Alt+ArrowLeft');
      await expect(page.locator('#page-title')).toHaveText('Overview');
    });

    test('Payments -> receipt page -> Back; Problem reports -> report -> Back', async ({page}) => {
      await openAdmin(page);
      await go(page, 'payments');
      await page.locator('.pay-card[data-payment="p1"]').getByRole('button', {name: 'View receipt'}).click();
      await page.getByRole('button', {name: 'Open as a page'}).click();
      await expect(page.locator('#page-title')).toHaveText('Receipt');
      await expect(page).toHaveURL(/receipt=p1/);
      await expect(back(page)).toHaveText('Back to Payments');
      await back(page).click();
      await expect(page.locator('.pay-card')).toHaveCount(2);
      await go(page, 'problems');
      await page.locator('.triage-row[data-report="r1"]').getByRole('button', {name: 'Open report'}).click();
      await expect(page.locator('#page-title')).toHaveText('Problem report');
      await expect(page.locator('.triage-row')).toHaveCount(1);
      await page.goBack();                                                         // the browser's own Back
      await expect(page.locator('.triage-row')).toHaveCount(2);
    });

    test('a direct link to a member goes Back to Users; never leaves the admin', async ({page}) => {
      await openAdmin(page, {path: '/admin-preview?s=users&member=su_907ff5744d19'});
      await expect(page.locator('#page-title')).toHaveText('Member su_907ff5744d19');
      await expect(back(page)).toHaveText('Back to Users');
      await back(page).click();
      await expect(page.locator('#page-title')).toHaveText('Users');
      expect(new URL(page.url()).pathname).toBe('/admin-preview');
    });

    test('an open confirm closes first (Escape and Back), with no navigation', async ({page}) => {
      await openAdmin(page);
      await go(page, 'payments');
      await page.locator('.pay-card[data-payment="p1"]').getByRole('button', {name: 'Refund in full'}).click();
      await expect(page.locator('.refund-confirm')).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(page.locator('.refund-confirm')).toHaveCount(0);
      await expect(page.locator('#page-title')).toHaveText('Payments');
      // The member page: its Background checks confirm closes on the first Back; the second Back leaves.
      await page.locator('.pay-card[data-payment="p1"]').getByRole('button', {name: 'Open member su_907ff5744d19'}).click();
      await expect(back(page)).toHaveText('Back to Payments');
      await page.locator('.bgv-panel .bgv-row[data-check="fir"]').getByRole('button', {name: 'Re-check result'}).click();
      await expect(page.locator('.bgv-confirm')).toBeVisible();
      await back(page).click();
      await expect(page.locator('.bgv-confirm')).toHaveCount(0);
      await expect(page.locator('#page-title')).toHaveText('Member su_907ff5744d19');
      await back(page).click();
      await expect(page.locator('#page-title')).toHaveText('Payments');
    });
  });
}

test.describe('Back for a confirm on the member card', () => {
  test.use({viewport: {width: 1280, height: 800}});
  test('Back closes the Background checks confirm before going anywhere', async ({page}) => {
    await openAdmin(page, {path: '/admin-preview?s=checks'});
    await page.locator('.vcard[data-user="su_907ff5744d19"] .vrow[data-check="court"]').getByRole('button', {name: 'Re-check result'}).click();
    await expect(page.locator('.bgv-confirm')).toBeVisible();
    await page.getByRole('button', {name: 'Open member su_907ff5744d19'}).click();
    await expect(page.locator('#page-title')).toHaveText('Member su_907ff5744d19');
    await expect(page.locator('#back-control')).toHaveText('Back to Verification & errors');
    await page.locator('#back-control').click();
    await expect(page.locator('#page-title')).toHaveText('Verification & errors');
    await page.locator('.vcard[data-user="su_907ff5744d19"] .vrow[data-check="fir"]').getByRole('button', {name: 'Re-check result'}).click();
    await page.keyboard.press('Escape');
    await expect(page.locator('.bgv-confirm')).toHaveCount(0);
    await expect(page.locator('#page-title')).toHaveText('Verification & errors');
  });
});
