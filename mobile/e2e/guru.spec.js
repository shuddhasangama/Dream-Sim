import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

for (const width of [320, 375, 414]) {
  test(`Free guided Guru at ${width}px uses only written answers and local starters`, async ({page}, info) => {
    await page.setViewportSize({width, height:800});
    // Instrument the local preview API, including requests invisible to fetch.
    await page.route('**/src/preview.js', async route => {
      const response = await route.fetch();
      const base = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
      await route.fulfill({response, body: base + `
        export function previewTransport() {
          const base = baseTransport();
          window.guideCalls = [];
          return async (path, method, ...args) => {
            window.guideCalls.push([path, method]);
            return base(path, method, ...args);
          };
        }`});
    });
    await page.goto('/');
    await signInMember(page);
    await page.locator('.p-tabbar').getByRole('button',{name:'Guru'}).click();
    const guide = page.locator('.guru-guide');
    await expect(guide).toContainText('Free dating guide');
    await expect(guide.locator('input,textarea,[contenteditable],#guru-mic,#guru-pay')).toHaveCount(0);
    await expect(guide).not.toContainText(/coach repl|subscribe|renew|₹|chat history/i);
    await expect(guide.locator('.guide-contact a')).toHaveAttribute('href','mailto:hello@dhashu.com');
    await expect(guide.locator('[data-nav="debrief"]')).toHaveCount(0);
    await expect(guide.locator('.guide-panel')).toHaveCount(5);
    await expect(guide.locator('.guide-panel[open]')).toHaveCount(0);
    await guide.locator('.guide-sharing>summary').click();
    await expect(guide.locator('.guide-sharing p')).toContainText('first Date Debrief');
    await guide.locator('.guide-starter>summary').click();
    const starter = guide.locator('.guide-starter p');
    const first = await starter.textContent();
    await guide.getByRole('button',{name:'Another question'}).click();
    await expect(starter).not.toHaveText(first);
    await guide.locator('.guide-faq>summary').click();
    const summaries = guide.locator('.guide-faq details summary');
    expect(await summaries.count()).toBeGreaterThanOrEqual(6);
    for (const summary of await summaries.all()) {
      await summary.click();
      await expect(guide.locator('.guide-faq details[open] p')).toBeVisible();
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const calls = await page.evaluate(() => window.guideCalls);
    expect(calls.some(([path]) => path.endsWith('/guidance'))).toBe(true);
    expect(calls.filter(([path]) => /\/guru\/|\/payments\/orders|\/payments\/offer\/guru/.test(path))).toEqual([]);
    await page.evaluate(() => scrollTo(0,0));
    await page.screenshot({path:info.outputPath('guide.png'),fullPage:true});
  });
}
