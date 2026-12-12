// quick-fixes item 11 (owner, 2 Dec): members see real dates ("This week · 5 – 11 Jan"), never "Week 48".
// Home, Week and REACH at 360 px with the preview API. Display only: the week number stays in the API.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const NO_WEEK_NUMBER = /\bWeek \d+|\bWEEK \d+|Since week/;

test.describe('real week dates at 360 px', () => {
  test.use({viewport: {width: 360, height: 800}});
  test('Home shows only the date range; Week keeps its heading; no screen shows a week number', async ({page}) => {
    await page.goto('/');
    await signInMember(page);
    await expect(page.locator('[data-ring]').first()).toBeVisible();
    const tabbar = page.locator('.p-tabbar');

    // Home
    await expect(page.locator('.h-avatar-stack .h-week-label')).toHaveText(/^\d{1,2}( [A-Z][a-z]{2})? – \d{1,2} [A-Z][a-z]{2}$/);
    await expect(page.locator('.h-avatar-stack .h-week-label')).not.toContainText('This week');
    await expect(page.locator('#app')).not.toContainText(NO_WEEK_NUMBER);

    // Week
    await tabbar.getByRole('button', {name: 'Week'}).click();
    await expect(page.locator('.demo-clock, .p-eyebrow').first()).toBeVisible();
    await expect(page.locator('#app')).toContainText(/This week · \d{1,2}/);
    await expect(page.locator('#app')).not.toContainText(NO_WEEK_NUMBER);

    // REACH
    await tabbar.getByRole('button', {name: 'Reach'}).click();
    await expect(page.locator('#app')).not.toContainText(NO_WEEK_NUMBER);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
});
