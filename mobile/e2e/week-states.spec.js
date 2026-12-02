// quick-fixes item 17 (owner, 2 Dec): every Week state renders its words and buttons, fits the screen and
// never shows a blank page. The preview API's own /api/v1/week answer (real day grid) is reshaped per state
// in the page; nothing else is mocked and no provider is called. Screenshots at 360 px for the report.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/quick-fixes/item-17/';
const RESHAPE = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const r = await base(path, method, ...rest);
    if (method === 'GET' && path === '/api/v1/week' && window.__weekState && r?.data?.data) r.data.data = window.__weekState(r.data.data);
    return r;
  };
}`;
const STATES = {
  waiting: {fn: `(d) => ({...d, prepared: false, matches: [], phase: 'before_week_start', clock: {...d.clock, day: 'Mon', hour: 9}})`,
            expect: [/appear here as the week opens/, /Matches arrive Monday/, /Match 1 in 3 h/]},
  'no-match': {fn: `(d) => ({...d, matches: [], empty_message: 'Nobody fit both your REACH and theirs this week.'})`,
               expect: [/No match this week/, /REACH refreshes on Sunday night/], button: 'Review REACH filters'},
  mutual: {fn: `(d) => ({...d, mode: 'locked_in', phase: 'match_3_open', lock_in: {id: 'l1', status: 'active', week: d.clock.week, dates_completed: 0}, date_plan: null})`,
           expect: [/It's mutual/, /by Thu 12:00/, /Pick your times/]},
  'date-set': {fn: `(d) => ({...d, mode: 'locked_in', phase: 'dates_live', lock_in: {id: 'l1', status: 'active', week: d.clock.week, dates_completed: 0}, date_plan: {id: 'p1', status: 'pending_signatures', datetime: '2026-01-10T19:00'}})`,
               expect: [/YOUR DATE/, /Pay ₹999 each and sign the plan/, /Date is set/]},
  reflect: {fn: `(d) => ({...d, phase: 'feedback_open', clock: {...d.clock, day: 'Sun', hour: 21}})`, expect: [/Reflect/]},
  'locked-in': {fn: `(d) => ({...d, mode: 'locked_in', phase: 'dates_live', lock_in: {id: 'l1', status: 'active', week: d.clock.week - 2, dates_completed: 2}})`,
                expect: [/REACH is closed for now/, /Dates completed/]},
  'post-dating': {fn: `(d) => ({...d, mode: 'post_dating', phase: 'dates_live'})`, expect: [/have sunset for you/]},
};

for (const [name, state] of Object.entries(STATES)) {
  test.describe(`Week state: ${name}`, () => {
    test.use({viewport: {width: 360, height: 800}});
    test('renders its words and buttons, fits 360 px at font scale 1.3', async ({page}) => {
      await page.route('**/src/preview.js', async (route) => {
        const response = await route.fetch();
        const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
        await route.fulfill({response, body: source + RESHAPE});
      });
      await page.addInitScript((fn) => { window.__weekState = eval(fn); }, state.fn);   // test-only reshaping of the mock answer
      await page.goto('/');
      await signInMember(page);
      await page.addStyleTag({content: 'html{font-size:130%}'});
      await page.locator('.p-tabbar').getByRole('button', {name: 'Week', exact: true}).click();
      const screen = page.locator('main.container');
      for (const re of state.expect) await expect(screen).toContainText(re);
      if (state.button) await expect(screen.getByRole('button', {name: state.button})).toBeVisible();
      await expect(screen).not.toContainText(/Week \d|undefined|NaN/);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      const wide = await screen.locator('.p-card, .wk-head, .wk-stage-row, .p-event-card').evaluateAll((els) => els.filter((e) => e.getBoundingClientRect().right > innerWidth + 1).length);
      expect(wide).toBe(0);
      await page.screenshot({path: `${SHOTS}week-${name}-360.png`, fullPage: true});
    });
  });
}
