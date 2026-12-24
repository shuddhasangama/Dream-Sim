// next-fixes item 9 (owner, 2 Dec): the Week page for a member with no match this week, at 360 px and font scale
// 1.3. Header "Waiting for next week" + "Your matches arrive Mon …, 12:00" + countdown, the server's own reason,
// plain moment labels with a description, the icon legend, and "Pick your times" only for a locked-in pair.
// The preview API's /api/v1/week answer is reshaped in the page (as week-states.spec.js does); no provider is called.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/next-fixes/';
const RESHAPE = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const r = await base(path, method, ...rest);
    if (method === 'GET' && path === '/api/v1/week' && window.__weekState && r?.data?.data) r.data.data = window.__weekState(r.data.data);
    return r;
  };
}`;
const WAITING = `(d) => ({...d, mode: 'dating', prepared: true, matches: [], lock_in: null, date_plan: null, phase: 'calendar_open',
  clock: {...d.clock, mode: 'simulation', day: 'Wed', hour: 20},
  schedule: {...d.schedule, grid: {...d.schedule.grid, days: d.schedule.grid.days.map((x) => ({...x, is_today: x.day === 'Wed'}))}},
  waiting: {code: 'joined_late', review_reach: false, next: {week: d.clock.week + 1, day: 'Mon', hour: 12},
    message: "You joined after this week's matching ran on Monday at 12:00. Your first matches arrive next week."}})`;
const MUTUAL = `(d) => ({...d, mode: 'locked_in', phase: 'calendar_open', lock_in: {id: 'l1', status: 'active', week: d.clock.week, dates_completed: 0}, date_plan: null, waiting: null})`;

async function openWeek(page, fn) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + RESHAPE});
  });
  await page.addInitScript((f) => { window.__weekState = eval(f); }, fn);   // test-only reshaping of the mock answer
  await page.goto('/');
  await signInMember(page);
  await page.addStyleTag({content: 'html{font-size:130%}'});
  await page.locator('.p-tabbar').getByRole('button', {name: 'Week', exact: true}).click();
  return page.locator('main.container');
}

async function fits(page, screen) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  const wide = await screen.locator('.p-card, .wk-head, .wk-stage-row, .wk-arrive, .wk-legend, .p-event-card').evaluateAll((els) => els.filter((e) => e.getBoundingClientRect().right > innerWidth + 1).length);
  expect(wide).toBe(0);
}

test.describe('Week: no match this week', () => {
  test.use({viewport: {width: 360, height: 800}});

  test('waiting header, the real reason, plain labels and the legend fit 360 px at font scale 1.3', async ({page}) => {
    const screen = await openWeek(page, WAITING);
    await expect(screen.locator('.wk-stage')).toHaveText('Waiting for next week');
    await expect(screen.locator('.wk-arrive')).toContainText(/Your matches arrive Mon \d{1,2} [A-Z][a-z]{2}, 12:00/);
    await expect(screen.locator('[data-countdown]')).toHaveText('4 d 16 h to go');
    await expect(screen.locator('[data-waiting-reason="joined_late"]')).toBeVisible();
    await expect(screen).not.toContainText(/Pick your times|Nobody fit both/);
    await expect(screen.getByRole('button', {name: 'Review REACH filters'})).toHaveCount(0);
    await expect(screen.locator('.card').filter({hasText: 'Next step'})).toContainText(/Your matches arrive Mon \d{1,2} [A-Z][a-z]{2}, 12:00 PM\. Nothing for you to do until then\./);
    // (e) the legend, drawn with our icons, under the day strip
    const legend = screen.locator('.wk-legend');
    await expect(legend).toBeVisible();
    await expect(legend.locator('.icon-slot')).toHaveCount(4);
    expect(await page.evaluate(() => document.querySelector('.p-day-strip').getBoundingClientRect().bottom <= document.querySelector('.wk-legend').getBoundingClientRect().top + 1)).toBe(true);
    // (c) plain labels with a description: Wednesday shows "Choose your date times"
    await expect(screen.locator('.p-event-title', {hasText: 'Choose your date times'})).toBeVisible();
    await expect(screen.locator('.p-event-hint').first()).toBeVisible();
    await expect(screen).not.toContainText(/undefined|NaN|Week \d/);
    await fits(page, screen);
    // Tuesday: "Decide on match 1 by Tue 12:00" wraps instead of clipping
    await screen.locator('.p-day-btn[data-day="1"]').click();
    await expect(screen.locator('.p-event-title', {hasText: 'Decide on match 1 by Tue 12:00'})).toBeVisible();
    const clipped = await screen.locator('.p-event-title').evaluateAll((els) => els.filter((el) => el.scrollWidth > el.clientWidth + 0.5).length);
    expect(clipped).toBe(0);
    await fits(page, screen);
    await page.screenshot({path: `${SHOTS}week-no-match-360.png`, fullPage: true});
  });

  test('a mutual-match member still sees Pick your times', async ({page}) => {
    const screen = await openWeek(page, MUTUAL);
    await expect(screen.locator('.wk-stage')).toHaveText('Pick your times');
    await expect(screen.locator('.wk-arrive')).toHaveCount(0);
    await fits(page, screen);
  });
});
