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
}

// The server may still return diagnostic reasons; the approved UI shows only
// the available count and the member-controlled filter review.
for (const width of [320, 375, 414]) {
 for (const [side,zero] of [['yours',YOURS],['theirs',THEIRS]]) {
  test(`REACH zero from ${side} at ${width}px stays concise and filters remain usable`, async ({page}) => {
   await page.setViewportSize({width,height:800});
   await openReach(page,zero);
   await expect(page.locator('[data-reach-headline]')).toHaveText('0 people available');
   await expect(page.locator('.reach-review-heading .p-eyebrow')).toHaveText('REACH — Reality Check');
   await expect(page.locator('[data-zero-reason]')).toHaveCount(0);
   await expect(page.getByText(zero.message,{exact:true})).toHaveCount(0);
   await expect(page.getByRole('button',{name:/Widen your distance|Change your distance filter/})).toHaveCount(0);
   const review=page.locator('.reach-filter-review');
   await expect(review).not.toHaveAttribute('open','');
   await review.locator(':scope > summary').click();
   await page.getByRole('button',{name:'Adjust Distance',exact:true}).click();
   const sheet=page.locator('.p-chip-sheet');
   await expect(sheet).toBeVisible();
   await expect(sheet.locator('.p-detail-title')).toHaveText('How far would you travel for a date?');
   await sheet.getByRole('button',{name:'Done',exact:true}).click();
   await expect(sheet).toHaveCount(0);
   await expect(review).toHaveAttribute('open','');
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  });
 }
}
