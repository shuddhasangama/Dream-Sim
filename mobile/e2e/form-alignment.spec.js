// dec3 phone fixes P (owner, 3 Dec): one form system. On Login, Sign-up, Stats and Settings, at 360 and 390 px and
// with 130 % text: every label's left edge equals its field's (±1 px), the text fields of a form share one width and
// a 48 px height, nothing scrolls sideways and no label is clipped. Preview data only.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const TEXTY = 'input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=range]), select, textarea';

async function measure(page, formSel) {
  return page.locator(formSel).first().evaluate((form, texty) => {
    const fields = [...form.querySelectorAll(texty)].filter((f) => f.offsetParent && !f.closest('.otp-input, [data-otp], .sr-only, .visually-hidden'));
    const out = {pairs: [], widths: [], heights: [], clipped: []};
    for (const f of fields) {
      // a number stepper (Less · value · More) is one control: its row is what lines up with the label
      const r = (f.closest('[data-stepper]') || f).getBoundingClientRect();
      const pair = f.closest('.height-ftin, .phone-row, .field-pair');   // side-by-side pairs where they belong (ft + in)
      const label = pair ? null : (f.id && form.querySelector(`label[for="${CSS.escape(f.id)}"]`) || f.closest('label'));
      if (label) {
        const range = document.createRange(); range.selectNodeContents(label);
        const first = [...range.getClientRects()].find((x) => x.width > 0);
        out.pairs.push({name: f.name || f.id, label: Math.round(first.left), field: Math.round(r.left)});
        if (label.scrollWidth > label.clientWidth + 1) out.clipped.push(f.name || f.id);
      }
      if (!pair && !f.closest('[data-stepper]')) out.widths.push(Math.round(r.width));
      out.heights.push(Math.round(r.height));
    }
    return out;
  }, TEXTY);
}
function check(m, where) {
  expect(m.pairs.length, `${where}: fields with labels`).toBeGreaterThan(0);
  for (const p of m.pairs) expect(Math.abs(p.label - p.field), `${where} ${p.name}: label ${p.label} vs field ${p.field}`).toBeLessThanOrEqual(1);
  expect(new Set(m.widths).size, `${where}: one field width ${m.widths}`).toBeLessThanOrEqual(1);
  for (const h of m.heights) expect(h, `${where}: field height`).toBe(48);
  expect(m.clipped, `${where}: clipped labels`).toEqual([]);
}
const noOverflow = async (page, where) => expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${where}: no sideways scroll`).toBe(true);

for (const width of [360, 390]) {
  for (const big of [false, true]) {
    test(`forms line up at ${width} px${big ? ' with 130 % text' : ''}: Login, Sign-up, Stats, Settings`, async ({page}) => {
      await page.setViewportSize({width, height: 860});
      if (big) await page.addInitScript(() => document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = 'html{font-size:130%!important}'; document.head.append(s); }));
      await page.goto('/');
      await expect(page.locator('#signin-form')).toBeVisible();
      await page.locator('[data-auth-intent="signup"]').click();
      await expect(page.getByRole('button', {name: /Send SMS code/})).toBeVisible();
      check(await measure(page, '#signin-form'), 'Sign-up'); await noOverflow(page, 'Sign-up');
      await page.locator('[data-auth-intent="login"]').click();
      await expect(page.getByLabel('Password', {exact: true})).toBeVisible();
      check(await measure(page, '#signin-form'), 'Login'); await noOverflow(page, 'Login');
      await signInMember(page);
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://stats'})));
      await page.locator('#dashboard-stats-form-basics > summary').click();
      await expect(page.locator('main form').first()).toBeVisible();
      check(await measure(page, 'main form'), 'Stats'); await noOverflow(page, 'Stats');
      await page.locator('#profile-settings').click();
      await page.locator('#open-settings').click();
      await expect(page.getByRole('heading', {level: 1, name: 'Settings'})).toBeVisible();
      await noOverflow(page, 'Settings');
      const clipped = await page.locator('main.container').evaluate((m) => [...m.querySelectorAll('label, .settings-row span, .settings-row small')].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim().slice(0, 30)));
      expect(clipped, 'Settings: clipped text').toEqual([]);
    });
  }
}
