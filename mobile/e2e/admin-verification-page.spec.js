// bgv-results "Verification page" + "Resets merged" (owner, 2 Dec): members, not operations. Buttons only where
// they apply (owner), confirm with a reason, the card updates in place and shows "Verified"; support sees no
// buttons; summary chips filter; the per-check-type table is collapsed; errors default to 7 days; the
// Verification resets menu item is gone and its old address lands here with a one-time note.
import {test, expect} from '@playwright/test';
import {openAdmin, go, RAW_CODES} from './fixtures/adminMock.js';

for (const width of [1280, 1024, 768]) {
  test.describe(`Verification & errors at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('needs-action cards, buttons, actions in place, chips, sections', async ({page}, info) => {
      const state = await openAdmin(page);
      await go(page, 'checks');
      const card = page.locator('.vcard[data-user="su_907ff5744d19"]');
      await expect(card).toContainText('98••••21');
      await expect(card).toContainText('waiting 1 day 4 h');
      await expect(card.locator('.stage')).toHaveText('Background checks');
      await expect(card.locator('.vblockers')).toContainText('+1 more');                 // whole items, never cut mid-word
      await expect(card.locator('.vrow[data-check="court"]').getByRole('button')).toHaveText(['Re-check result']);
      await expect(card.locator('.vrow[data-check="court"]')).toContainText('No new search, no extra charge.');
      await expect(card.locator('.vrow[data-check="employment"]').getByRole('button')).toHaveText(['Satisfied', 'Not satisfied', 'Waive']);
      await expect(card.locator('.vrow[data-check="documents"]').getByRole('button')).toHaveText(['Satisfied', 'Not satisfied']);
      const stalled = page.locator('.vcard[data-user="su_stall"]');
      await expect(stalled).toContainText('City not chosen yet');
      await expect(stalled.getByRole('button', {name: 'Reset this step'})).toHaveCount(1);
      await expect(card.getByRole('button', {name: 'Reset this step'})).toHaveCount(0);
      // Re-check: an optional reason, then the card updates in place.
      await card.locator('.vrow[data-check="court"]').getByRole('button', {name: 'Re-check result'}).click();
      const confirm = card.locator('.bgv-confirm');
      // quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): the reason is optional and prefilled with a default,
      // so an empty reason is no longer refused; the owner's typed reason is still sent as typed.
      await expect(confirm.locator('textarea')).toHaveValue('Re-check: collect the existing result');
      expect(state.actions || []).toEqual([]);
      await confirm.locator('textarea').fill('Lookup never reached Signzy (worker log).');
      await confirm.getByRole('button', {name: 'Confirm'}).click();
      await expect(page.locator('.admin-toast')).toContainText('Result lookup queued');
      expect(state.actions).toEqual(['recheck']);
      // Employment Satisfied: this member passes -> "Verified" in place.
      await page.locator('.vcard[data-user="su_907ff5744d19"] .vrow[data-check="employment"]').getByRole('button', {name: 'Satisfied', exact: true}).click();
      await page.locator('.vcard[data-user="su_907ff5744d19"] .bgv-confirm textarea').fill('Payslip seen on a video call.');
      await page.locator('.vcard[data-user="su_907ff5744d19"] .bgv-confirm').getByRole('button', {name: 'Confirm'}).click();
      await expect(page.locator('.vcard.is-verified')).toContainText('Verified');
      expect(state.actions).toEqual(['recheck', 'review:satisfied']);
      // Summary chips filter the in-progress list.
      await page.getByRole('button', {name: /Member's turn/}).click();
      await expect(page.locator('.vprogress')).toHaveCount(1);
      await expect(page.locator('.vprogress')).toContainText("Member's turn");
      await page.getByRole('button', {name: /Member's turn/}).click();
      await expect(page.locator('.vprogress')).toHaveCount(2);
      // Sections: pauses, errors (7 days, Show older), technical detail collapsed, recent resets collapsed.
      await expect(page.locator('#provider-pauses')).toContainText('No provider is paused.');
      await expect(page.locator('#recent-errors')).toContainText('No errors in the last 7 days.');
      await page.getByRole('button', {name: 'Show older (1)'}).click();
      await expect(page.locator('#recent-errors')).toContainText('Verification summary');
      await expect(page).toHaveURL(/errs=all/);
      const tech = page.locator('#technical-detail');
      expect(await tech.evaluate((d) => d.open)).toBe(false);
      await tech.locator('summary').click();
      await expect(tech).toContainText('FIR result');
      await expect(tech).toContainText('DigiLocker session');
      await page.getByRole('button', {name: 'Refresh report'}).click();
      await expect.poll(() => page.locator('#technical-detail').evaluate((d) => d.open)).toBe(true);   // Refresh keeps it open
      await expect(page.locator('#recent-resets summary')).toContainText('Recent resets (1)');
      const text = await page.locator('main').innerText();
      expect(text).not.toMatch(RAW_CODES);
      await page.screenshot({path: info.outputPath(`verification-${width}.png`), fullPage: true});
      expect(state.errors).toEqual([]);
    });

    test('support sees the members but no buttons', async ({page}) => {
      await openAdmin(page, {role: 'support', sections: ['overview', 'users', 'sessions', 'checks']});
      await go(page, 'checks');
      await expect(page.locator('.vcard')).toHaveCount(2);
      await expect(page.locator('.vcard button[data-action]')).toHaveCount(0);
      await expect(page.locator('.vcard').getByRole('button', {name: 'Reset this step'})).toHaveCount(0);
      await expect(page.locator('.vinfo').first()).toContainText('No reset:');
    });

    test('resets merged: no menu item; the old address opens here with a one-time note', async ({page}) => {
      await openAdmin(page, {path: '/admin-preview?s=resets'});
      await expect(page.locator('#page-title')).toHaveText('Verification & errors');
      await expect(page).toHaveURL(/s=checks/);
      await expect(page.locator('.resets-note')).toContainText('Resets are now on this page');
      await expect(page.locator('#navigation button[data-section="resets"]')).toHaveCount(0);
      await page.getByRole('button', {name: 'Refresh report'}).click();
      await expect(page.locator('.resets-note')).toHaveCount(0);                              // one time only
    });
  });
}
