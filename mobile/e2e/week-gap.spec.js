// dec3 batch (Week): no empty band between the screen header and the Next step card.
// dec3 phone fixes N (owner, 3 Dec; deliberately changed from 16–20 px): one 12 px (±2) rhythm between the header,
// the Next step card and "How your week works" (they used to be 18 px and then touching, 0 px).
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

for (const width of [360, 390]) {
  test(`Week at ${width} px: header, Next step and How your week works are 12 px apart`, async ({page}, info) => {
    await page.setViewportSize({width, height: 800});
    await page.goto('/');
    await signInMember(page);
    await page.locator('.p-tab', {hasText: 'Week'}).click();
    const card = page.locator('section.card', {has: page.getByRole('heading', {name: 'Next step', exact: true})}).first();
    await expect(card).toBeVisible();
    // Production has no preview banner: measure from the app header to the card as members see it.
    await page.addStyleTag({content: 'aside.preview{display:none!important}'});
    const [gap, gap2] = await page.evaluate(() => {
      const bar = document.querySelector('.brandbar').getBoundingClientRect().bottom;
      const card = [...document.querySelectorAll('section.card')].find((c) => c.querySelector('h2')?.textContent.trim() === 'Next step');
      const how = document.querySelector('main.container > [data-explainer="how-week"]');
      return [card.getBoundingClientRect().top - bar, how.getBoundingClientRect().top - card.getBoundingClientRect().bottom];
    });
    await page.screenshot({path: info.outputPath(`week-${width}.png`)});
    expect(Math.abs(gap - 12), `header → Next step ${gap}`).toBeLessThanOrEqual(2);              // no big band, no crowding
    expect(Math.abs(gap2 - 12), `Next step → How your week works ${gap2}`).toBeLessThanOrEqual(2);
  });
}
