import {test, expect} from '@playwright/test';
import {neighbourhoodFields} from '../src/signupStats.js';
import {readFileSync} from 'node:fs';

const places = JSON.parse(readFileSync(new URL('../../launch_neighbourhoods.json', import.meta.url), 'utf8')).Bangalore;

test('signup supports whole zones, three plus two and exclusive Any', async ({page}) => {
  const markup = neighbourhoodFields('Bangalore', [], {neighbourhoods_by_city:{Bangalore:places}}, String);
  await page.goto('/');
  await page.evaluate(async html => {
    const {bindFormKit} = await import('/src/ui/limitChoice.js');
    document.body.innerHTML = '<form>' + html + '</form>';
    bindFormKit(document.querySelector('form'));
  }, markup);
  const saved = () => page.locator('form').evaluate(f => new FormData(f).getAll('s__neighbourhoods').sort());
  await page.locator('details summary').click();
  const search = page.locator('[data-chip-filter]');
  const south = page.locator('[data-zone-all="South"]');
  const southeast = page.locator('[data-zone-all="South East"]');
  const any = page.locator('[data-area-any]');
  await search.fill('South');
  await expect(southeast).toBeHidden();
  await south.click();
  expect(await saved()).toEqual(['btm-layout','electronic-city','jayanagar','jp-nagar','koramangala']);
  await south.click();
  await search.fill('South, South East');
  await southeast.click();
  await south.click();
  expect(await saved()).toHaveLength(3);
  await page.locator('[value="koramangala"]').check();
  await page.locator('[value="jayanagar"]').check();
  expect(await saved()).toEqual(['bellandur','hsr-layout','jayanagar','koramangala','sarjapur-road']);
  await search.fill('HSR');
  await expect(southeast).toBeHidden();
  await any.check();
  expect(await saved()).toEqual(['Any']);
  await page.locator('[value="hsr-layout"]').check();
  expect(await saved()).toEqual(['hsr-layout']);
});
