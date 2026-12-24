// The Week header and calendar now precede the Next step card. Check the gaps between adjacent sections.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

for (const width of [360, 390]) {
  test(`Week at ${width} px: header and calendar fit without blank bands around Next step`, async ({page}, info) => {
    await page.setViewportSize({width, height: 800});
    await page.goto('/');
    await signInMember(page);
    await page.locator('.p-tab', {hasText: 'Week'}).click();
    const card = page.locator('section.card', {has: page.getByRole('heading', {name: 'Next step', exact: true})}).first();
    await expect(card).toBeVisible();
    // Production has no preview banner: measure from the app header to the card as members see it.
    await page.addStyleTag({content: 'aside.preview{display:none!important}'});
    const [gap, gap2, gap3] = await page.evaluate(() => {
      const bar = document.querySelector('.brandbar').getBoundingClientRect().bottom;
      const card = [...document.querySelectorAll('section.card')].find((c) => c.querySelector('h2')?.textContent.trim() === 'Next step');
      const how = document.querySelector('main.container > [data-explainer="how-week"]');
      const header = document.querySelector('.wk-head');
      return [header.getBoundingClientRect().top - bar, card.getBoundingClientRect().top - card.previousElementSibling.getBoundingClientRect().bottom,
        how.getBoundingClientRect().top - how.previousElementSibling.getBoundingClientRect().bottom];
    });
    await page.screenshot({path: info.outputPath(`week-${width}.png`)});
    expect(Math.abs(gap - 16), 'header to calendar').toBeLessThanOrEqual(2);
    expect(Math.abs(gap2 - 4), 'legend to next step').toBeLessThanOrEqual(2);
    expect(gap3, 'event list to explainer').toBeGreaterThanOrEqual(0);
    expect(gap3).toBeLessThanOrEqual(16);
  });
}
