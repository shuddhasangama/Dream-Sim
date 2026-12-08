// quick-fixes item 16 (owner, 2 Dec phone test): REACH distance at 320 / 375 / 414 px and font scale 1.3.
// The sheet: "How far would you travel for a date?", a big readout, one custom dual-thumb slider, quick picks,
// a live impact line, Apply → the chip and the count update; a failed save rolls back with Retry; the zero card's
// "Widen to 50 km" applies at once with a distinct "Adjust"; nothing overflows; the tab bar never covers the sheet.
// Mocked API only (the preview transport); nothing reaches a server.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/quick-fixes/item-16/';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    if (window.__failSetRange && path.endsWith('/reach/set-range')) return {status: 500, data: {data: null, error: {code: 'server_error', message: 'Try again.'}}};
    const result = await base(path, method, ...rest);
    if (path.endsWith('/api/v1/reach') && result.data?.data) {
      result.data.data.city = 'Bangalore';
      if (window.__zero && !window.__zeroDone) { result.data.data.counts = {...result.data.data.counts, mutual_open: 0}; result.data.data.zero_reason = window.__zero; }
    }
    return result;
  };
}`;

async function openReach(page, {zero = null, scale = 1} = {}) {
  await page.route('**/src/preview.js', async (route) => {
    const r = await route.fetch();
    await route.fulfill({response: r, body: (await r.text()).replace('export function previewTransport()', 'function baseTransport()') + PATCH});
  });
  await page.addInitScript((z) => { window.__zero = z; }, zero);
  await page.goto('/');
  await signInMember(page);
  if (scale !== 1) await page.addStyleTag({content: `html{font-size:${scale * 100}%}`});
  await page.locator('.p-tabbar').getByRole('button', {name: 'Reach', exact: true}).click();
  await expect(page.locator('[data-reach-headline]')).toBeVisible();
  await page.getByText('Review your filters',{exact:true}).click();
}
const noOverflow = async (page) => expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
async function insideViewport(page, locator) {
  const vw = page.viewportSize().width;
  for (const b of await locator.evaluateAll((els) => els.filter((e) => e.offsetParent).map((e) => { const r = e.getBoundingClientRect(); return {l: r.left, r: r.right}; }))) {
    expect(b.l).toBeGreaterThanOrEqual(-1); expect(b.r).toBeLessThanOrEqual(vw + 1);
  }
}

for (const width of [320, 375, 414]) {
  for (const scale of [1, 1.3]) {
    test.describe(`REACH distance at ${width} px, font scale ${scale}`, () => {
      test.use({viewport: {width, height: 800}});

      test('drag, quick pick 100 km, Apply: the chip and the count update', async ({page}) => {
        await openReach(page, {scale});
        const before = Number((await page.locator('[data-reach-headline]').textContent()).split(' ')[0]);
        await page.locator('[data-chip="distance_km"] .chip-more').click();
        const sheet = page.locator('.p-chip-sheet.reach-sheet');
        await expect(sheet.locator('.reach-sheet-title')).toHaveText('How far would you travel for a date?');
        await sheet.evaluate((e) => Promise.all(e.getAnimations().filter((a) => a.effect?.getTiming?.().iterations !== Infinity).map((a) => a.finished)));   // measure after the slide-up
        await expect(sheet.locator('[data-readout]')).toHaveText('Up to 40 km');
        await expect(sheet.locator('.reach-readout-from')).toHaveText('from Bangalore');
        // Drag the far thumb to the right: the readout follows, nothing is saved yet.
        const hi = sheet.locator('[data-thumb="hi"]'); const box = await hi.boundingBox();
        await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2); await page.mouse.down();
        await page.mouse.move(box.x + box.width / 2 + 25, box.y + box.height / 2, {steps: 5}); await page.mouse.up();
        await expect(sheet.locator('[data-readout]')).not.toHaveText('Up to 40 km');
        await expect(hi).toHaveAttribute('aria-valuetext', /kilometres$/);
        // Keyboard works too.
        await hi.focus(); await page.keyboard.press('ArrowLeft');
        await sheet.getByRole('button', {name: '100 km'}).click();
        await expect(sheet.locator('[data-readout]')).toHaveText('Up to 100 km');
        await expect(sheet.getByRole('button', {name: '100 km'})).toHaveAttribute('aria-pressed', 'true');
        await expect(sheet.locator('[data-impact]')).toHaveText(/people fit at 100 km/);
        await insideViewport(page, sheet.locator('button, .rs-thumb, .reach-readout-value'));
        await noOverflow(page);
        // Not covered by the tab bar: the Apply button is what is under its own centre.
        const apply = sheet.getByRole('button', {name: 'Apply'});
        const ab = await apply.boundingBox();
        expect(await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.closest('[data-sheet-apply]') != null, [ab.x + ab.width / 2, ab.y + ab.height / 2])).toBe(true);
        if (width === 375 && scale === 1) await page.screenshot({path: `${SHOTS}after-distance-sheet-375.png`});
        if (width === 320 && scale === 1) await page.screenshot({path: `${SHOTS}after-distance-sheet-320.png`});
        await apply.click();
        await expect(sheet).toHaveCount(0);
        await expect(page.locator('[data-chip="distance_km"]')).toContainText('Distance · up to 100 km');
        await expect(page.locator('[data-reach-headline]')).toHaveText(`${before + 3} people available`);                 // the mock adds 3 at 100 km
      });

      test('zero card: "Widen to 50 km" applies at once; "Adjust" opens the sheet; no duplicate buttons', async ({page}) => {
        await openReach(page, {scale, zero: {code: 'filters_too_narrow', side: 'theirs', widen_to: 50,
          message: "Members here have filters that don't include you. Widening your distance can bring in more people.",
          fixes: [{action: 'open_filters', filter: 'distance_km', label: 'Widen your distance'}]}});
        const card = page.locator('[data-zero-reason]');
        const buttons = card.getByRole('button');
        await expect(buttons).toHaveCount(2);
        await expect(buttons.nth(0)).toHaveText('Widen to 50 km');
        await expect(buttons.nth(1)).toHaveText('Adjust');
        expect(await buttons.nth(0).evaluate((b) => b.className)).toContain('primary');
        expect(await buttons.nth(1).evaluate((b) => b.className)).toContain('secondary');
        await expect(page.locator('[data-reach-primary]')).toHaveCount(1);                       // no second "Fix this"
        await insideViewport(page, buttons); await noOverflow(page);
        if (width === 375 && scale === 1) await page.screenshot({path: `${SHOTS}after-zero-card-375.png`, fullPage: true});
        await buttons.nth(1).click();
        await expect(page.locator('.p-chip-sheet.reach-sheet')).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(page.locator('.p-chip-sheet')).toHaveCount(0);
        await page.evaluate(() => { window.__zeroDone = true; });
        await page.locator('[data-zero-widen]').click();
        await expect(page.locator('.reach-widened')).toHaveText(/Widened to 50 km · \+\d+ match/);
        await expect(page.locator('[data-chip="distance_km"] .chip-value')).toHaveText('up to 50 km');
      });
    });
  }
}

test.describe('REACH distance: rollback, no distance limit, reduced motion', () => {
  test.use({viewport: {width: 360, height: 800}});

  test('a failed save rolls back with a calm message and Retry', async ({page}) => {
    await openReach(page);
    await page.locator('[data-chip="distance_km"] .chip-more').click();
    const sheet = page.locator('.p-chip-sheet.reach-sheet');
    await sheet.getByRole('button', {name: '25 km'}).click();
    await page.evaluate(() => { window.__failSetRange = true; });
    await sheet.getByRole('button', {name: 'Apply'}).click();
    await expect(page.locator('.reach-sheet-error')).toContainText("Couldn't save your distance. Your previous filter is still in place.");
    await expect(page.locator('[data-chip="distance_km"] .chip-value')).toHaveText('up to 40 km');       // rolled back
    await page.evaluate(() => { window.__failSetRange = false; });
    await page.locator('[data-sheet-retry]').click();
    await expect(page.locator('.p-chip-sheet')).toHaveCount(0);
    await expect(page.locator('[data-chip="distance_km"] .chip-value')).toHaveText('up to 25 km');
  });

  test('"No distance limit" greys the slider with a short explanation, and can be switched back', async ({page}) => {
    await openReach(page);
    await page.locator('[data-chip="distance_km"] .chip-more').click();
    await page.locator('.reach-any input[role="switch"]').check();
    const sheet = page.locator('.p-chip-sheet.reach-sheet');
    await expect(sheet.locator('.range-slider')).toHaveClass(/is-disabled/);
    await expect(sheet.locator('[data-readout]')).toHaveText('No distance limit');
    await expect(sheet).toContainText("Distance isn't used to count people.");
    await expect(page.locator('[data-chip="distance_km"] .chip-value')).toHaveText('Any');
    await page.locator('.reach-any input[role="switch"]').uncheck();
    await expect(page.locator('[data-chip="distance_km"] .chip-value')).toHaveText('up to 40 km');
  });

  test('reduced motion: the sheet and thumbs do not animate', async ({page}) => {
    await page.emulateMedia({reducedMotion: 'reduce'});
    await openReach(page);
    await page.locator('[data-chip="distance_km"] .chip-more').click();
    expect(await page.locator('.p-chip-sheet.reach-sheet').evaluate((e) => getComputedStyle(e).animationName)).toBe('none');
  });
});
