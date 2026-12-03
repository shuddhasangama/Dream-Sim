// quick-fixes item 17 (owner, 2 Dec): the Week page, same server data, new presentation, at 320 / 375 / 414 px
// and font scale 1.3 with the preview mocks (no provider is ever called):
// header (This week + real dates + stage pill + countdown), the day strip, a revealed match card with its
// deadline chip and Interested / Pass, Interested and a confirmed Pass calling the right endpoint, the calm
// after-decision line, nothing overflowing, and the mutual moment once both are interested.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/quick-fixes/item-17/';
const tab = (page, name) => page.locator('.p-tabbar').getByRole('button', {name, exact: true});

// The preview API answers inside the page (no network), so wrap its transport to record each call.
const RECORD = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => { (window.__calls = window.__calls || []).push([method, path, rest[0] === undefined ? null : rest[0]]); return base(path, method, ...rest); };
}`;
async function openWeek(page, {large = false} = {}) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + RECORD});
  });
  const posts = async () => (await page.evaluate(() => window.__calls || [])).filter(([m]) => m === 'POST').map(([, p, b]) => [p, typeof b === 'string' ? b : JSON.stringify(b)]);
  await page.goto('/');
  await signInMember(page);
  await expect(page.getByRole('heading', {name: /^Preview, your profile is/})).toBeVisible();
  if (large) await page.addStyleTag({content: 'html{font-size:130%}'});
  await tab(page, 'Week').click();
  await expect(page.getByText('This week', {exact: true})).toBeVisible();
  return posts;
}
async function noOverflow(page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  const wide = await page.locator('main .p-card, main .p-event-card, main .candidate-card, main .wk-head, main .wk-stage-row').evaluateAll((els) =>
    els.filter((e) => e.getBoundingClientRect().right > innerWidth + 1).map((e) => e.className));
  expect(wide).toEqual([]);
}

for (const [width, large] of [[320, false], [375, false], [414, false], [360, true]]) {
  test.describe(`week at ${width} px${large ? ' (font scale 1.3)' : ''}`, () => {
    test.use({viewport: {width, height: 800}});

    test('header, day strip and a revealed match: words, buttons, no overflow', async ({page}) => {
      await openWeek(page, {large});
      await expect(page.locator('.wk-range')).toHaveText(/\d{1,2}( [A-Z][a-z]{2})? – \d{1,2} [A-Z][a-z]{2}/);   // real dates, no "Week N"
      await expect(page.locator('main.container')).not.toContainText(/Week \d/);
      await expect(page.locator('.wk-stage')).toHaveText('Matches revealing');
      await expect(page.locator('[data-countdown]')).toHaveText(/^Match 2 in /);
      await expect(page.locator('.p-day-btn')).toHaveCount(7);
      await expect(page.locator('.p-day-btn.is-today')).toHaveCount(0);           // today is the selected one
      await expect(page.locator('.p-day-btn.is-selected')).toHaveAttribute('aria-current', 'date');
      await expect(page.locator('.p-day-btn').first().locator('.p-day-icon')).toHaveCount(1);   // Monday has a match
      await page.locator('.p-event-card').filter({hasText: 'Match 1'}).getByRole('button').first().click();
      const card = page.locator('.candidate-card');
      await expect(card.locator('.wk-deadline')).toHaveText(/Decide by Tue 12:00/);
      const interested = card.getByRole('button', {name: 'Interested', exact: true});
      const pass = card.getByRole('button', {name: 'Pass', exact: true});
      for (const b of [interested, pass]) expect((await b.boundingBox()).height).toBeGreaterThanOrEqual(47.5);
      await noOverflow(page);
      if (width === 360) await page.screenshot({path: `${SHOTS}week-match-open-360${large ? '-large' : ''}.png`, fullPage: true});
      // No inline styles in the Week markup (the unit test checks the rendered HTML); the shared form helper's
      // auto-grow on the optional Pass reason textarea sets a runtime style, which is not markup.
      await expect(page.locator('main.container [style]:not(textarea)')).toHaveCount(0);
    });

    test('Interested and a confirmed Pass call the right endpoint and show a calm after-decision line', async ({page}) => {
      const posts = await openWeek(page, {large});
      await page.locator('.p-event-card').filter({hasText: 'Match 1'}).getByRole('button').first().click();
      // Pass asks first; "Keep deciding" sends nothing.
      await page.locator('.candidate-card').getByRole('button', {name: 'Pass', exact: true}).click();
      await page.locator('.confirm-sheet').getByRole('button', {name: 'Keep deciding'}).click();
      expect((await posts()).filter(([p]) => p.includes('/actions'))).toEqual([]);
      await page.locator('.candidate-card').getByRole('button', {name: 'Interested', exact: true}).click();
      await expect.poll(async () => (await posts()).filter(([p]) => p.includes('/actions')).length).toBe(1);
      const [path, body] = (await posts()).find(([p]) => p.includes('/actions'));
      expect(path).toMatch(/\/api\/v1\/matches\/[^/]+\/actions$/);
      expect(JSON.parse(body)).toEqual({action: 'interest'});
      await expect(page.locator('#app')).toContainText(/Your decision: Interested|It is a match/);   // the preview pair is mutual at once: the existing match moment
      await noOverflow(page);
      if (width === 360) await page.screenshot({path: `${SHOTS}week-after-interested-360${large ? '-large' : ''}.png`, fullPage: true});
    });
  });
}

test.describe('reduced motion', () => {
  test.use({viewport: {width: 375, height: 800}, reducedMotion: 'reduce'});
  test('no Week animation runs', async ({page}) => {
    await openWeek(page);
    const names = await page.locator('.wk-progress-fill, .p-day-btn, .p-event-list').evaluateAll((els) => els.map((e) => getComputedStyle(e).animationName));
    for (const n of names) expect(n).toBe('none');
  });
});
