// next-fixes items 6 and 7 (owner, 2 Dec evening admin test), at 1280 and 1024 px.
// 6: the Verification rules sticky footer: Discard and Review changes have visible text with readable contrast
//    on the dark bar, are 44 px tall and show a focus ring; every button on a dark background (the side menu) too.
// 7: Admin › Guru: equal stat cards with a two-line title area, the cost card "Not set" with a hint and the
//    variable name in code style, and the chart (3-4 y ticks, value labels, a zero baseline, a tooltip, an
//    empty state). Mocked API only (fixtures/adminMock.js); the real template, CSS and JS.
import {test, expect} from '@playwright/test';
import {openAdmin, go, SECTIONS, now} from './fixtures/adminMock.js';
import {readFileSync} from 'node:fs';

const RULES = JSON.parse(readFileSync(new URL('./fixtures/rulesPage.json', import.meta.url), 'utf8'));

// WCAG contrast of an element's text against the first opaque background behind it.
const contrastOf = (locator) => locator.evaluate((node) => {
  const rgb = (s) => (s.match(/[\d.]+/g) || []).map(Number);
  const lum = ([r, g, b]) => { const c = [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  let bg = null;
  for (let e = node; e && !bg; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length >= 3 && (c.length < 4 || c[3] > 0.9)) bg = c; }
  const fg = rgb(getComputedStyle(node).color), a = lum(fg), b = lum(bg || [255, 255, 255]);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
});

function usage(over = {}) {
  const day = (i) => new Date((now - (13 - i) * 86400) * 1000 + 19800000).toISOString().slice(0, 10);
  return {members_today: 3, members_7d: 9, members_30d: 14, messages_today: 27, messages_7d: 180, ai_replies_7d: 120, guided_replies_7d: 60, together_7d: 4,
    helpful_30d: 31, not_helpful_30d: 2, cost_estimate_30d_inr: null, cost_per_reply_inr: null, ai_replies_30d: 258, counting_since: day(0),
    chart: Array.from({length: 14}, (_, i) => ({day: day(i), messages: [0, 4, 9, 12, 3, 0, 18, 25, 14, 7, 30, 22, 11, 27][i], members: i % 4})), ...over};
}
async function openGuru(page, u) {
  const state = await openAdmin(page);
  await page.route('**/api/reports/guru**', (r) => r.fulfill({json: {generated_at: now, rows: [], ai_configured: false, model: null, guru_testers: 1, billing_mode: 'test'}}));
  await page.route('**/api/guru/admin**', (r) => r.fulfill({json: {generated_at: now, mode: 'paid', active_subscribers: 0, price_label: '₹199/month', max_days: 365, default_days: 30, mode_history: [],
    status: {subscriptions: null, subscriptions_detail: null, plan_set: false, billing_mode: 'test', guru_mode: 'paid', can_subscribe: null, reason: 'Not checked yet.', checked_at: null},
    usage: u, subscribers: {active: 0, grace: 0, cancelled: 0, locked: 0, renewals_next_7_days: 0, new_this_month: 0, cancelled_this_month: 0, money_paise: {this_month: {test: 0, live: 0}, last_month: {test: 0, live: 0}}, note: ''},
    members: {rows: [], page: 1, has_more: false, total: 0, testers_env: 0}}}));
  await go(page, 'guru');
  await expect(page.locator('.guru-metrics')).toBeVisible();
  return state;
}

for (const width of [1280, 1024]) {
  test.describe(`admin next fixes at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('item 6: rules footer buttons have visible, readable text on the dark bar, 44 px, hover and focus', async ({page}) => {
      const state = await openAdmin(page, {sections: [...SECTIONS, 'rules']});
      await page.route('**/api/reports/rules**', (r) => r.fulfill({json: {...RULES.page, history: []}}));
      await go(page, 'rules');
      await page.locator('.rules-card[data-step="fir"] .rules-review input[role="switch"]').click();
      const footer = page.locator('.rules-footer');
      await expect(footer).toBeVisible();
      for (const name of ['Discard', 'Review changes']) {
        const button = footer.getByRole('button', {name});
        await expect(button).toBeVisible();
        await expect(button).toHaveText(name);
        expect((await button.boundingBox()).height, name).toBeGreaterThanOrEqual(44);
        expect(await contrastOf(button), `${name} contrast`).toBeGreaterThanOrEqual(4.5);
      }
      // Review changes is the primary; Discard is a light outline on the dark bar.
      // dec3 phone fixes (owner, 3 Dec; deliberately changed): no terracotta button backgrounds: on the charcoal bar the
      // primary is a warm-white pill with charcoal text.
      await expect(footer.getByRole('button', {name: 'Review changes'})).toHaveCSS('background-color', 'rgb(252, 251, 249)');
      const discard = footer.getByRole('button', {name: 'Discard'});
      expect(await discard.evaluate((e) => getComputedStyle(e).borderTopStyle)).not.toBe('none');
      const before = await discard.evaluate((e) => getComputedStyle(e).backgroundColor);
      await discard.hover();
      await expect.poll(() => discard.evaluate((e) => getComputedStyle(e).backgroundColor)).not.toBe(before);
      await discard.focus();
      await page.keyboard.press('Shift+Tab'); await page.keyboard.press('Tab');           // keyboard focus shows the ring
      expect(await discard.evaluate((e) => getComputedStyle(e).outlineStyle)).not.toBe('none');
      expect(state.errors).toEqual([]);
    });

    test('item 6: every button on a dark background in admin has readable text', async ({page}) => {
      await openAdmin(page);
      if (width < 1024) await page.getByRole('button', {name: 'Menu'}).click();
      const buttons = page.locator('.on-dark button:visible');
      const count = await buttons.count();
      expect(count).toBeGreaterThan(3);
      for (let i = 0; i < count; i += 1) {
        const b = buttons.nth(i);
        if (!(await b.innerText()).trim()) continue;                                    // icon-only buttons carry aria-labels
        expect(await contrastOf(b), await b.innerText()).toBeGreaterThanOrEqual(4.5);
      }
    });

    test('item 7: equal stat cards, cost card "Not set", chart with ticks, values, baseline and tooltip', async ({page}) => {
      const state = await openGuru(page, usage());
      const cards = page.locator('.guru-metrics .stat-card');
      expect(await cards.count()).toBeGreaterThanOrEqual(6);
      const boxes = await cards.evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); const l = e.querySelector('.metric-label').getBoundingClientRect(); const m = e.querySelector('.metric').getBoundingClientRect(); return {top: Math.round(r.top), h: Math.round(r.height), label: Math.round(l.height), metric: Math.round(m.top - r.top)}; }));
      const rows = Object.values(boxes.reduce((acc, b) => { (acc[b.top] ||= []).push(b); return acc; }, {}));
      for (const row of rows) {
        expect(new Set(row.map((b) => b.h)).size, 'equal card heights in a row').toBe(1);
        expect(new Set(row.map((b) => b.label)).size, 'one fixed two-line title area').toBe(1);
        expect(new Set(row.map((b) => b.metric)).size, 'numbers line up').toBe(1);
      }
      const cost = page.locator('.stat-card').filter({hasText: 'estimate'});
      await expect(cost.locator('.metric')).toHaveText('Not set');
      await expect(cost.locator('.note')).toHaveText('Set a cost per AI reply in settings to see an estimate.');
      await expect(cost.locator('code.stat-code')).toHaveText('DHASHU_GURU_REPLY_COST_INR');
      expect(await cost.locator('code.stat-code').evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBe(true);   // wraps, never spills
      // the chart
      const ticks = page.locator('.guru-svg .guru-tick');
      expect(await ticks.count()).toBeGreaterThanOrEqual(3);
      expect(await ticks.count()).toBeLessThanOrEqual(4);
      await expect(page.locator('.guru-svg .guru-grid.is-base')).toHaveCount(1);
      await expect(page.locator('.guru-bar-value')).toHaveCount(12);                     // 14 days, two with no messages
      await expect(page.locator('.guru-bar').nth(10).locator('title')).toContainText('30');
      const widest = await page.locator('.guru-bar-fill:not(.is-zero)').evaluateAll((els) => Math.max(...els.map((e) => e.getBoundingClientRect().width)));
      expect(widest).toBeLessThanOrEqual(40);
      await expect(page.locator('.guru-bar-fill:not(.is-zero)').first()).toHaveCSS('fill', 'rgb(158, 79, 53)');
      await page.locator('.guru-bar').nth(10).focus();
      await expect(page.locator('.guru-bar').nth(10)).toBeFocused();
      await expect(page.locator('.guru-admin')).not.toContainText(/NaN|undefined/);
      expect(state.errors).toEqual([]);
    });

    test('item 7: a set cost shows the estimate; no messages shows the empty state', async ({page}) => {
      await openGuru(page, usage({cost_per_reply_inr: 0.25, cost_estimate_30d_inr: 64.5, chart: usage().chart.map((d) => ({...d, messages: 0}))}));
      await expect(page.locator('.stat-card').filter({hasText: 'estimate'}).locator('.metric')).toHaveText('₹64.5');
      await expect(page.locator('.guru-chart-empty')).toHaveText('No Guru messages in the last 14 days. The chart fills in as members use Guru.');
      await expect(page.locator('.guru-bar-value')).toHaveCount(0);
    });
  });
}
