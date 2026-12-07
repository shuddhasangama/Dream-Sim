// verify-screen-reorg: at 375 px the Verification screen shows at most 5 top-level cards in each state,
// and the header and "Your steps" are one group. Screenshots go to ../outputs/verify-reorg/ (not tracked).
import {test, expect} from '@playwright/test';
import {states} from '../tests/fixtures/verifyStates.js';

test.use({viewport: {width: 375, height: 800}});

for (const [name, data] of Object.entries(states)) {
  test(`375 px: ${name} shows at most 5 top-level cards`, async ({page}) => {
    await page.goto('/'); await page.getByLabel('Phone number').waitFor();
    await page.evaluate(async (data) => {
      const {render} = await import('/src/screens/verification.js');
      const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
      document.querySelector('#app').innerHTML = render({data, safe});
    }, data);
    const cards = page.locator('.verify-flow > .card, .verify-flow > .verify-group');
    const n = await cards.count();
    let visible = 0;
    for (let i = 0; i < n; i++) if (await cards.nth(i).isVisible()) visible++;
    expect(visible, `${name}: ${visible} visible cards`).toBeLessThanOrEqual(5);
    await expect(page.locator('.verify-group > .verify-here')).toBeVisible();
    await expect(page.locator('.verify-group > .verify-stepper')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);   // no sideways scroll
    await page.waitForTimeout(400);                                                                      // the header's fade-in has finished
    await page.screenshot({path: `../outputs/verify-reorg/${name}-375.png`, fullPage: true});
  });
}
