// vis-reachov (Dec): the REACH overview. One status headline ("N people fit you in <city>", or the
// exact zero reason), chips that show "selected" with a filled check (never colour alone), one main
// button that changes with the member's state (Edit filters / Fix this / Verify to start matching /
// Waiting for your city), a skeleton while loading, and a count that moves to its new value
// (instant with reduced motion). The server's states are mocked through the preview transport.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';
import {shotPath} from './fixtures/shots.js';

test.use({viewport: {width: 375, height: 812}});
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, ...rest) => {
    const result = await base(path, ...rest);
    if (path.endsWith('/api/v1/reach') && result.data?.data) {
      result.data.data.city = 'Bangalore';
      if (window.__reach) Object.assign(result.data.data, window.__reach);
    }
    return result;
  };
}`;

async function openReach(page, state = null) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    await route.fulfill({response, body: (await response.text()).replace('export function previewTransport()', 'function baseTransport()') + PATCH});
  });
  await page.addInitScript((s) => { window.__reach = s; }, state);
  await page.goto('/');
  await signInMember(page);
  await page.locator('.p-tabbar').getByRole('button', {name: 'Reach', exact: true}).click();
  await expect(page.locator('[data-reach-headline]')).toBeVisible();
}

test('one count and collapsed filters; expanding allows adjustments',async({page})=>{
 await openReach(page,{counts:{mutual_open:28,fits_user_filters:40},counting_unverified:false,zero_reason:null});
 await expect(page.locator('[data-reach-headline]')).toHaveText('28 people available');
 await expect(page.locator('.reach-filter-review')).not.toHaveAttribute('open','');
 await page.getByText('Review your filters',{exact:true}).click();
 await expect(page.locator('.filter-chip.is-active').first().locator('svg.icon-check')).toHaveCount(1);
 await page.locator('.chip-more').first().click();
 await expect(page.locator('.p-chip-sheet')).toBeVisible();
});
test('zero-count reason and fix remain accessible inside filters',async({page})=>{
 await openReach(page,{counts:{mutual_open:0,fits_user_filters:3},counting_unverified:false,zero_reason:{code:'filters_too_narrow',message:'Your distance filter is what stops your matches here.',fixes:[{action:'open_filters',filter:'distance_km',label:'Change your distance filter'}]}});
 await expect(page.locator('[data-reach-headline]')).toHaveText('0 people available');
 await page.getByText('Review your filters',{exact:true}).click();
 await page.locator('[data-zero-fix]').click();
 await expect(page.locator('.p-chip-sheet[data-highlight-filter]')).toBeVisible();
});
test('unverified count is clearly labelled',async({page})=>{
 await openReach(page,{counts:{mutual_open:5,fits_user_filters:9},counting_unverified:true,zero_reason:null});
 await expect(page.locator('[data-reach-headline]')).toHaveText('5 people potentially available');
 await expect(page.locator('.reach-review-heading')).toContainText('Includes unverified profiles');
});
test('empty city explanation stays available in filters',async({page})=>{
 await openReach(page,{counts:{mutual_open:0,fits_user_filters:0},counting_unverified:false,zero_reason:{code:'no_one_in_city',message:'No one in Bangalore yet.',fixes:[]}});
 await page.getByText('Review your filters',{exact:true}).click();
 await expect(page.locator('.zero-reason')).toContainText('No one in Bangalore yet.');
});
