// dec3 phone fixes (owner, 3 Dec): Admin › Signzy pauses. An ACTIVE pause card has "Resume now" (owner only); it asks
// for a short reason in the shared reason box (1–200 characters) and posts it with the CSRF token; "Signzy calls today"
// lists today's provider calls by operation. The real admin template, CSS and JS; the API answers synthetic data
// shaped like /api/reports/signzy and /api/signzy/resume (tested against a database in test_dec3_signzy_credits.py).
import {test, expect} from '@playwright/test';
import {openAdmin, go, now} from './fixtures/adminMock.js';

const PAUSE = {environment: 'preproduction', operation: '*', error_code: 'credits_exhausted', active: true, paused_at: now - 600, paused_until: null,
  resume: 'automatic', scope: 'all', recheck_count: 1, last_recheck_at: now - 300, next_recheck_at: now + 600, resume_reason: null,
  reason: 'Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.'};
const CALLS = {day: '2026-12-02', total: 5, rows: [
  {environment: 'preproduction', operation: 'digilocker_create_url', kind: 'check (may use a credit)', count: 3},
  {environment: 'preproduction', operation: 'probe', kind: 'probe (no credit)', count: 2}]};

async function openSignzy(page, {canResume = true} = {}) {
  const state = await openAdmin(page);
  const box = {resumed: false, posts: []};
  await page.route(/\/api\/reports\/signzy(\?.*)?$/, (r) => r.fulfill({json: {generated_at: now, backoff_minutes: [5, 15, 60], can_resume: canResume, calls_today: CALLS,
    rows: box.resumed ? [{...PAUSE, active: false, resume_reason: 'Resumed by the owner: ' + box.posts[0].body.reason}] : [PAUSE]}}));
  await page.route('**/api/signzy/resume', (r) => {
    box.posts.push({body: r.request().postDataJSON(), csrf: r.request().headers()['x-csrf-token']});
    box.resumed = true;
    return r.fulfill({json: {ok: true, resumed: 1}});
  });
  await expect(page.locator('#workspace')).toBeVisible();
  await go(page, 'signzy');
  await expect(page.locator('.pause-card')).toBeVisible();
  return {state, box};
}

test.describe('Signzy pauses: Resume now and calls today', () => {
  test('owner resumes an active pause with a short reason; it is posted once with the CSRF token', async ({page}) => {
    const {state, box} = await openSignzy(page);
    const card = page.locator('.pause-card[data-code="credits_exhausted"]');
    await expect(card).toContainText('All Signzy checks');
    await expect(card).toContainText('Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.');
    const resume = card.getByRole('button', {name: 'Resume now'});
    await expect(resume).toBeVisible();
    expect((await resume.boundingBox()).height).toBeGreaterThanOrEqual(44);
    await expect(resume).toHaveCSS('background-color', 'rgb(37, 33, 31)');          // the charcoal primary pill
    await resume.click();
    const sheet = card.locator('.reason-confirm');
    await expect(sheet).toBeVisible();
    const reason = sheet.locator('textarea');
    await expect(reason).toBeFocused();
    await sheet.getByRole('button', {name: 'Resume now'}).click();                  // empty reason: refused in the box
    await expect(sheet.locator('.reason-error')).toHaveText('Write a short reason.');
    expect(box.posts).toHaveLength(0);
    await reason.fill('x'.repeat(201));
    await sheet.getByRole('button', {name: 'Resume now'}).click();
    await expect(sheet.locator('.reason-error')).toContainText('200 characters');
    expect(box.posts).toHaveLength(0);
    await reason.fill('Signzy added credits (ticket confirmed)');
    await sheet.getByRole('button', {name: 'Resume now'}).click();
    await expect(page.locator('.pause-card')).toHaveCount(0);
    await expect(page.getByText('Resolved: Resumed by the owner: Signzy added credits (ticket confirmed)')).toBeVisible();
    expect(box.posts).toEqual([{body: {environment: 'preproduction', operation: '*', reason: 'Signzy added credits (ticket confirmed)'}, csrf: 'synthetic'}]);
    expect(state.errors).toEqual([]);
  });

  test('Cancel closes the box and sends nothing', async ({page}) => {
    const {box} = await openSignzy(page);
    await page.locator('.pause-card').getByRole('button', {name: 'Resume now'}).click();
    await page.locator('.reason-confirm').getByRole('button', {name: 'Cancel'}).click();
    await expect(page.locator('.reason-confirm')).toHaveCount(0);
    expect(box.posts).toHaveLength(0);
  });

  test('without the owner permission there is no Resume now', async ({page}) => {
    await openSignzy(page, {canResume: false});
    await expect(page.locator('.pause-card')).toBeVisible();
    await expect(page.getByRole('button', {name: 'Resume now'})).toHaveCount(0);
  });

  test('Signzy calls today lists every call by operation, probes marked as using no credit', async ({page}) => {
    await openSignzy(page);
    const calls = page.locator('.signzy-calls');
    await expect(calls.locator('h2')).toHaveText('Signzy calls today: 5');
    await expect(calls.locator('li[data-operation="digilocker_create_url"]')).toContainText('3 · digilocker_create_url');
    await expect(calls.locator('li[data-operation="probe"]')).toContainText('probe (no credit)');
  });
});
