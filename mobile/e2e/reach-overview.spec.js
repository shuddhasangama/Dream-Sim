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

test('one headline with the count and city; selected chips show a filled check; Edit filters opens a filter', async ({page}) => {
  await openReach(page, {counts: {mutual_open: 28, fits_user_filters: 40}, counting_unverified: false, zero_reason: null});
  await expect(page.locator('[data-reach-headline]')).toHaveText('28 people fit you in Bangalore');
  const active = page.locator('.filter-chip.is-active');
  if (await active.count()) await expect(active.first().locator('svg.icon-check')).toHaveCount(1);
  await expect(page.locator('.filter-chip:not(.is-active) svg.icon-check')).toHaveCount(0);
  await expect(page.locator('.chip-more').first()).not.toContainText('⋯');      // our icon, not a character
  const main = page.locator('[data-reach-primary]');
  await expect(main).toHaveText('Edit filters');
  expect((await main.boundingBox()).height).toBeGreaterThanOrEqual(44);
  await main.click();
  await expect(page.locator('.p-chip-sheet')).toBeVisible();
  await page.screenshot({path: shotPath('reach-overview-375.png')});
});

test('the main button follows the state: fix, verify, waiting for the city', async ({page}) => {
  const zero = {code: 'filters_too_narrow', side: 'yours', filter: 'distance_km', message: 'Your distance filter is what stops your matches here.',
    fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Change your distance filter'}]};
  await openReach(page, {counts: {mutual_open: 0, fits_user_filters: 3}, counting_unverified: false, zero_reason: zero});
  await expect(page.locator('[data-reach-headline]')).toHaveText('Your distance filter is what stops your matches here.');
  // quick-fixes item 16 (owner, 2 Dec; markup changed, same intent): the zero card's own fix is now the one main
  // button (it was duplicated by a separate "Fix this" that did the same thing); it still opens the filter highlighted.
  await expect(page.locator('[data-reach-primary]')).toHaveText('Change your distance filter');
  await page.locator('[data-reach-primary]').click();
  await expect(page.locator('.p-chip-sheet[data-highlight-filter]')).toBeVisible();
});

test('unverified members are asked to verify; an empty city says it is waiting, with the reason', async ({page}) => {
  await openReach(page, {counts: {mutual_open: 5, fits_user_filters: 9}, counting_unverified: true, zero_reason: null});
  await expect(page.locator('[data-reach-headline]')).toContainText('verify to start matching');
  await expect(page.locator('[data-reach-primary]')).toHaveText('Verify to start matching');
});

test('waiting for your city: the button is disabled and says why', async ({page}) => {
  await openReach(page, {counts: {mutual_open: 0, fits_user_filters: 0}, counting_unverified: false,
    zero_reason: {code: 'no_one_in_city', message: 'No one in Bangalore yet.', fixes: []}});
  const main = page.locator('[data-reach-primary="waiting"]');
  await expect(main).toHaveText('Waiting for your city');
  await expect(main).toBeDisabled();
  await expect(page.locator('#reach-primary-why')).toContainText('Your filters are saved');
});

test('with reduced motion the count changes at once', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await openReach(page, {counts: {mutual_open: 12, fits_user_filters: 20}, counting_unverified: false, zero_reason: null});
  await expect(page.locator('.reach-count')).toHaveText('12');
  await expect(page.locator('.reach-count.is-changing')).toHaveCount(0);
});
