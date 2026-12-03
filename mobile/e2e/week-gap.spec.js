// dec3 batch (Week): no empty band between the screen header and the Next step card (16–20 px).
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

for (const width of [360, 390]) {
  test(`Week at ${width} px: the Next step card sits 16–20 px under the header`, async ({page}, info) => {
    await page.setViewportSize({width, height: 800});
    await page.goto('/');
    await signInMember(page);
    await page.locator('.p-tab', {hasText: 'Week'}).click();
    const card = page.locator('section.card', {has: page.getByRole('heading', {name: 'Next step', exact: true})}).first();
    await expect(card).toBeVisible();
    // Production has no preview banner: measure from the app header to the card as members see it.
    await page.addStyleTag({content: 'aside.preview{display:none!important}'});
    const gap = await page.evaluate(() => {
      const bar = document.querySelector('.brandbar').getBoundingClientRect().bottom;
      const card = [...document.querySelectorAll('section.card')].find((c) => c.querySelector('h2')?.textContent.trim() === 'Next step');
      return Math.round(card.getBoundingClientRect().top - bar);
    });
    await page.screenshot({path: info.outputPath(`week-${width}.png`)});
    expect(gap).toBeGreaterThanOrEqual(16);
    expect(gap).toBeLessThanOrEqual(20);
  });
}
