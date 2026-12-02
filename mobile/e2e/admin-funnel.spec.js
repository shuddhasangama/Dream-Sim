// bgv-results "Funnel fix" (owner, Admin > Overview, 2 Dec 12:03): every row reads "4 · 1 left (20%)" or "—",
// never "--1", "-0" or a negative percent; conversion from sign-ups; the biggest drop is marked; the City and
// Joined filters use the shared chevron (no native arrow); bars grow and numbers count up (reduced motion: at once).
import {test, expect} from '@playwright/test';
import {openAdmin} from './fixtures/adminMock.js';

for (const width of [1280, 1024, 768]) {
  test.describe(`funnel at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('row text, biggest drop, conversion, chevron selects', async ({page}, info) => {
      const state = await openAdmin(page);
      const rows = page.locator('.funnel li');
      await expect(rows).toHaveCount(8);
      await expect(rows.nth(0)).toContainText('5');
      await expect(rows.nth(1)).toContainText('4 · 1 left (20%)');
      await expect(rows.nth(2)).toContainText('2 · 2 left (50%)');
      await expect(rows.nth(3)).toContainText('2 · — · 2 unknown');
      await expect(rows.nth(4)).toContainText('2 · —');
      await expect(rows.nth(5)).toContainText('40% of sign-ups');
      await expect(rows.nth(7)).toContainText('0 · 2 left (100%)');
      await expect(rows.nth(7).locator('.biggest-drop')).toHaveText('Biggest drop');
      await expect(page.locator('.biggest-drop')).toHaveCount(1);
      const text = await page.locator('.funnel-card').innerText();
      expect(text).not.toMatch(/--\d|−-|-0\b|-\d+%|NaN|undefined/);
      await expect(page.locator('.funnel-card')).toContainText('Cumulative: a member counts at every step');
      for (const name of ['funnel_city', 'funnel_days']) {
        const look = await page.locator(`select[name="${name}"]`).evaluate((s) => { const c = getComputedStyle(s); return {appearance: c.appearance || c.webkitAppearance, image: c.backgroundImage}; });
        expect(look.appearance).toBe('none');
        expect(look.image).toContain('svg');
      }
      await page.locator('select[name="funnel_days"]').selectOption('7');
      await expect.poll(() => state.funnel).toBeGreaterThan(1);
      // A step still opens the members stuck before it.
      await rows.nth(4).getByRole('button').click();
      await expect.poll(() => state.requests.some((r) => r.includes('filter=stuck%3Apaid'))).toBe(true);
      await page.screenshot({path: info.outputPath(`funnel-${width}.png`), fullPage: true});
      expect(state.errors).toEqual([]);
    });
  });
}

test.describe('funnel motion', () => {
  test.use({viewport: {width: 1280, height: 900}});
  test('bars grow from 0 and numbers count up to the exact value', async ({page}) => {
    await openAdmin(page);
    const fill = page.locator('.funnel li').nth(1).locator('.bar span');
    await expect.poll(() => fill.evaluate((s) => s.style.width)).toBe('80%');
    await expect(page.locator('.funnel li').nth(1).locator('.drop strong')).toHaveText('4');
    await expect(page.locator('.metric').first()).toHaveText('1,23,456');            // Indian grouping, counted up
  });
  test.describe('reduced motion', () => {
    test.use({reducedMotion: 'reduce'});
    test('everything shows at once', async ({page}) => {
      await openAdmin(page);
      await expect(page.locator('.funnel li')).toHaveCount(8);
      expect(await page.locator('.funnel li').nth(1).locator('.bar span').evaluate((s) => [s.style.width, getComputedStyle(s).transitionDuration])).toEqual(['80%', '0s']);
      expect(await page.locator('.metric').first().textContent()).toBe('1,23,456');
    });
  });
});
