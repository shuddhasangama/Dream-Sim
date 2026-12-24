// dec3 phone fixes O (owner, 3 Dec): the public web pages on the one shared base and stylesheet, from the REAL
// local backend (tools/e2e_server.py). At 360px: the mark and the footer links are there, nothing overflows
// sideways, the fonts are our own files and nothing is requested from another host. A screenshot of each.
import {test, expect} from '@playwright/test';
import {shotPath} from '../e2e/fixtures/shots.js';

const BACKEND = 'http://127.0.0.1:5000';
const PAGES = [
  ['delete-account', '/delete-account', 'How to delete your DhaShu account'],
  ['refund-policy', '/refund-policy', 'Refund & cancellation policy'],
  ['privacy', '/privacy', 'Your data, handled with truth and trust.'],
  ['return', '/public/signzy/digilocker/callback/' + 'a'.repeat(32), 'DigiLocker step finished'],
];

test.use({viewport: {width: 360, height: 780}});

for (const [name, path, heading] of PAGES) {
  test(`public page ${name}: shared look at 360px, own fonts, no outside requests`, async ({page}) => {
    const outside = [], errors = [];
    page.on('request', (r) => {
      // Chromium can report the return page's app handoff as a request even
      // though the route below aborts it. It is not an external web resource.
      if (name === 'return' && r.url() === 'dhashu://verify/digilocker') return;
      if (!r.url().startsWith(BACKEND + '/') && !r.url().startsWith('data:')) outside.push(r.url());
    });
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => {
      // The desktop test browser has no installed DhaShu protocol handler.
      if (name === 'return' && ["dhashu:", "dhashu://verify/digilocker"].some(url => m.text() === "Failed to launch '" + url + "' because the scheme does not have a registered handler.")) return;
      if (m.type() === 'error') errors.push(m.text());
    });
    // The return page tries to open the app by itself; keep the test page here.
    await page.route(/^(dhashu|intent):/, (r) => r.abort());
    const response = await page.goto(BACKEND + path);
    expect(response.status()).toBe(200);
    await expect(page.locator('h1').first()).toHaveText(heading);
    for (const section of ['.site-header', '.site-footer']) {
      const wordmark = page.locator(`${section} img.site-wordmark`);
      await expect(wordmark).toBeVisible();
      await expect(wordmark).toHaveAttribute('alt', 'DhaShu');
      await expect(wordmark).toHaveAttribute('src', '/static/dhashu-wordmark-20261209.png');
      await expect.poll(() => wordmark.evaluate((image) => image.complete && image.naturalWidth > 0)).toBe(true);
    }
    for (const label of ['Privacy policy', 'Refund policy', 'Delete your account']) {
      await expect(page.locator('.site-footer').getByRole('link', {name: label})).toBeVisible();
    }
    await expect(page.locator('.site-footer')).toContainText('Start with truth. Build with trust.');
    const width = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
    expect(width[0]).toBeLessThanOrEqual(width[1]);                                   // nothing wider than 360px
    const fonts = await page.evaluate(async () => { await document.fonts.load('600 24px Newsreader'); await document.fonts.load('400 17px "DM Sans"'); await document.fonts.ready;
      return {newsreader: document.fonts.check('600 24px Newsreader'), dmSans: document.fonts.check('400 17px "DM Sans"')}; });
    expect(fonts).toEqual({newsreader: true, dmSans: true});                         // our own font files
    for (const file of ['dmsans-variable.ttf', 'newsreader-variable.ttf']) expect((await page.request.get(`${BACKEND}/static/fonts/${file}`)).status()).toBe(200);
    expect(await page.locator('h1').first().evaluate((el) => getComputedStyle(el).fontFamily)).toMatch(/Newsreader/);
    expect(outside).toEqual([]);
    expect(errors).toEqual([]);
    await page.screenshot({path: shotPath(`public-${name}-360.png`, 'public-pages'), fullPage: true});
  });
}
