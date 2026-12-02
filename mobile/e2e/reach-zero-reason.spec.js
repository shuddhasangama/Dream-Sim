// signup-pay (owner, real phone, 1 Dec): REACH showed 0 and a fix that read like "fill your
// nationality" although nationality was filled. Now the reason says whose filter it is, names it as
// a filter, and the fix opens THAT filter highlighted; when only other members' filters block it,
// no fix the member can't make is offered, only widening distance. The server's reason is mocked
// here (its wording is tested in test_ramya_tasks.py); this checks what the app does with it.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, ...rest) => {
    const result = await base(path, ...rest);
    if (path.endsWith('/api/v1/reach') && window.__zero && result.data?.data) {
      result.data.data.counts = {...result.data.data.counts, mutual_open: 0};
      result.data.data.zero_reason = window.__zero;
    }
    return result;
  };
}`;
const YOURS = {code: 'filters_too_narrow', side: 'yours', filter: 'distance_km',
  message: 'Your distance filter is what stops your matches here. Setting your distance filter to Any would add 3 people whose filters also include you.',
  fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Change your distance filter', adds: 3}]};
const THEIRS = {code: 'filters_too_narrow', side: 'theirs',
  message: "Members here have filters that don't include you. 2 members here fit your filters, but only they can change their own filters. Widening your distance can bring in more people.",
  fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Widen your distance'}]};

async function openReach(page, zero) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    await route.fulfill({response, body: (await response.text()).replace('export function previewTransport()', 'function baseTransport()') + PATCH});
  });
  await page.addInitScript((z) => { window.__zero = z; }, zero);
  await page.goto('/');
  await signInMember(page);
  await page.locator('.p-tabbar').getByRole('button', {name: 'Reach', exact: true}).click();
  return page.locator('[data-zero-reason="filters_too_narrow"]');
}

for (const width of [320, 375, 414]) {
  test.describe(`REACH zero reason at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('your filter: named as a filter, and the fix opens that filter highlighted', async ({page}) => {
      const reason = await openReach(page, YOURS);
      await expect(reason).toContainText('Your distance filter');
      await expect(reason).not.toContainText(/\b(fill|missing|complete your)\b/i);
      await reason.getByRole('button', {name: 'Change your distance filter'}).click();
      const sheet = page.locator('.p-chip-sheet');
      await expect(sheet).toBeVisible();
      await expect(sheet).toHaveClass(/is-highlighted/);
      await expect(sheet).toHaveAttribute('data-highlight-filter', 'distance_km');
      // quick-fixes item 16 (owner, 2 Dec; wording changed, same intent): the distance sheet asks the question plainly.
      await expect(sheet.locator('.p-detail-title')).toHaveText('How far would you travel for a date?');
      await expect(sheet.locator('.zero-focus-note')).toBeVisible();
      await sheet.getByRole('button', {name: 'Done'}).click();
      await expect(page.locator('.p-chip-sheet')).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });

    test("their filters: says so plainly and offers only what the member can do", async ({page}) => {
      const reason = await openReach(page, THEIRS);
      await expect(reason).toContainText("Members here have filters that don't include you");
      await expect(reason.getByRole('button')).toHaveCount(1);
      await expect(reason.getByRole('button', {name: 'Widen your distance'})).toBeVisible();
    });
  });
}
