// dec3 phone fixes (owner, 3 Dec, item P): one admin form system, checked on the admin sign-in at 360 and 390 px, at
// the normal text size and with html{font-size:130%}: every label's left edge equals its field's (±1 px), the fields
// share one width and are 48 px tall, the sign-in button is a full-width pill at the bottom, no sideways scroll and
// nothing clipped. Same routing as admin-login.spec.js: the real template, CSS and JS; the API answers 401.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);

async function openLogin(page, width, large) {
  await page.setViewportSize({width, height: 800});
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    try { return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))}); } catch { return r.fulfill({status: 404, body: ''}); }
  });
  await page.route(/\/api\//, (r) => r.fulfill({status: 401, json: {error: 'Sign in with your admin account.', code: 'authentication_required'}}));
  await page.goto('/admin-preview');
  await expect(page.locator('#login')).toBeVisible();
  if (large) await page.addStyleTag({content: 'html{font-size:130%}'});
}

for (const width of [360, 390]) {
  for (const large of [false, true]) {
    test(`admin sign-in form at ${width} px${large ? ' with 130% text' : ''}: aligned labels, one field size, nothing clipped`, async ({page}) => {
      await openLogin(page, width, large);
      const form = await page.evaluate(() => {
        const box = (e) => { const r = e.getBoundingClientRect(); return {left: r.left, right: r.right, width: r.width, height: r.height, top: r.top}; };
        const card = box(document.querySelector('.login-card'));
        const fields = ['email', 'password', 'code'].map((id) => {
          const input = document.getElementById(id);
          const label = input.closest('label');
          // The label's own text starts at the label box's left edge (no indent, no padding).
          const range = document.createRange(); range.selectNodeContents(label.firstChild);
          const text = range.getBoundingClientRect();
          const cs = getComputedStyle(label);
          return {id, label: box(label), text: {left: text.left, right: text.right}, field: box(input), weight: cs.fontWeight, size: cs.fontSize,
                  color: cs.color, radius: getComputedStyle(input).borderTopLeftRadius};
        });
        const submit = box(document.querySelector('.login-submit'));
        const eye = box(document.getElementById('password-toggle'));
        const clipped = [...document.querySelectorAll('.login-card *')].filter((e) => {
          const cs = getComputedStyle(e); if (cs.display === 'none' || e.closest('[hidden]')) return false;
          return e.scrollWidth > e.clientWidth + 1 && ['hidden', 'clip'].includes(cs.overflowX) && e.tagName !== 'INPUT';
        }).map((e) => e.id || e.className || e.tagName);
        return {card, fields, submit, eye, clipped, overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth};
      });
      expect(form.overflow).toBeLessThanOrEqual(0);                                   // no sideways scroll
      expect(form.clipped).toEqual([]);
      const width0 = form.fields[0].field.width;
      for (const f of form.fields) {
        expect(Math.abs(f.text.left - f.field.left), `${f.id}: label text left = field left`).toBeLessThanOrEqual(1);
        expect(Math.abs(f.label.left - f.field.left), `${f.id}: label left = field left`).toBeLessThanOrEqual(1);
        expect(Math.abs(f.field.width - width0), `${f.id}: one field width`).toBeLessThanOrEqual(1);
        expect(Math.round(f.field.height), `${f.id}: 48 px`).toBe(48);
        expect(f.field.left).toBeGreaterThanOrEqual(form.card.left);                  // inside the card
        expect(f.field.right).toBeLessThanOrEqual(form.card.right + 0.5);
        expect(f.text.right).toBeLessThanOrEqual(form.card.right);
        expect(f.weight).toBe('600');
        expect(f.color).toBe('rgb(37, 33, 31)');
        expect(f.radius).toBe('12px');
        if (!large) expect(f.size).toBe('14px');
      }
      // The eye is inside the password field, vertically centred, with a 44 px tap area.
      const pw = form.fields[1].field;
      expect(form.eye.width).toBeGreaterThanOrEqual(44); expect(form.eye.height).toBeGreaterThanOrEqual(44);
      expect(form.eye.right).toBeLessThanOrEqual(pw.right + 0.5); expect(form.eye.left).toBeGreaterThanOrEqual(pw.left);
      expect(Math.abs((form.eye.top + form.eye.height / 2) - (pw.top + pw.height / 2))).toBeLessThanOrEqual(1);
      // A full-width primary pill at the bottom, aligned with the fields.
      expect(Math.abs(form.submit.left - form.fields[0].field.left)).toBeLessThanOrEqual(1);
      expect(Math.abs(form.submit.width - width0)).toBeLessThanOrEqual(1);
      expect(form.submit.top).toBeGreaterThan(form.fields[2].field.top);
      expect(form.submit.height).toBeGreaterThanOrEqual(48);
      const submit = page.locator('.login-submit');
      await expect(submit).toHaveCSS('background-color', 'rgb(37, 33, 31)');
      expect(parseFloat(await submit.evaluate((e) => getComputedStyle(e).borderTopLeftRadius))).toBeGreaterThanOrEqual(24);
      // Placeholders are muted hints, never the label.
      for (const id of ['email', 'password', 'code']) {
        const ph = await page.locator('#' + id).getAttribute('placeholder');
        const label = (await page.locator('#' + id).evaluate((e) => e.closest('label').firstChild.textContent)).trim();
        expect(ph).not.toBe(label);
      }
    });
  }
}
