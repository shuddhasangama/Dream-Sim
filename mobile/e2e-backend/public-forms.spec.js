// dec3 phone fixes P (owner, 3 Dec): ONE form system on every public web page with fields, from the REAL local
// backend (tools/e2e_server.py). At 360 and 390px, each also with html{font-size:130%}: every label starts on its
// field's left edge (±1px), the fields of a form share one width and are 48px high, the password eye sits inside
// its field (44px, centred), the primary button is full width, nothing overflows sideways and no label is clipped.
// This test server runs without secure sign-in, so /signin redirects to /signup (checked as the real page) and
// /account/delete is reached through its seeded-member sign-in; the member's local-only password (no SMS) is
// only used to show the wrong-password error. The real sign-in template, and sign-up / contact states that need
// set-up, are rendered by the test server at /__e2e/form/<name>.
import {test, expect} from '@playwright/test';
import {shotPath} from '../e2e/fixtures/shots.js';

const BACKEND = 'http://127.0.0.1:5000';
const SIZES = [360, 390];
const FONTS = [['100', ''], ['130', 'html{font-size:130% !important}']];

async function measure(page) {
  return page.evaluate(() => {
    const box = (el) => { const r = el.getBoundingClientRect(); return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height}; };
    const forms = [...document.querySelectorAll('form.pf-form')].map((form) => {
      const content = (el) => el.clientWidth - parseFloat(getComputedStyle(el).paddingLeft) - parseFloat(getComputedStyle(el).paddingRight);
      const fields = [...form.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio])')].map((input) => {
        const label = document.querySelector(`label[for="${input.id}"]`);
        const field = input.closest('.pf-field');
        return {id: input.id, input: box(input), room: content(input.closest('.card, form')), label: label ? box(label) : null,
          labelClipped: label ? label.scrollWidth > label.clientWidth : null,
          helpAndError: field ? !!(field.querySelector('.pf-help') && field.querySelector('.pf-error')) : false,
          eye: input.parentElement.querySelector('.password-eye') ? box(input.parentElement.querySelector('.password-eye')) : null,
          type: input.type, placeholderAsLabel: !label && !!input.placeholder};
      });
      const primary = form.querySelector('.pf-actions > button[type=submit]');
      return {action: form.getAttribute('action'), form: box(form), fields, primary: primary ? box(primary) : null,
        clientWidth: form.clientWidth - parseFloat(getComputedStyle(form).paddingLeft) - parseFloat(getComputedStyle(form).paddingRight)};
    });
    const clippedText = [...document.querySelectorAll('.pf-label, .pf-help, .pf-error, .pf-actions button')]
      .filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent.trim());
    return {forms, clippedText, scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth};
  });
}

function check(m, where) {
  expect(m.forms.length, where).toBeGreaterThan(0);
  expect(m.scrollWidth, `${where}: horizontal overflow`).toBeLessThanOrEqual(m.clientWidth);
  expect(m.clippedText, `${where}: clipped text`).toEqual([]);
  for (const form of m.forms) {
    const at = `${where} form ${form.action}`;
    const widths = form.fields.map((f) => f.input.width);
    for (const f of form.fields) {
      expect(f.label, `${at} #${f.id} has a label`).not.toBeNull();
      expect(f.placeholderAsLabel, `${at} #${f.id}`).toBe(false);
      expect(Math.abs(f.label.left - f.input.left), `${at} #${f.id} label left edge`).toBeLessThanOrEqual(1);
      expect(f.label.bottom, `${at} #${f.id} label above field`).toBeLessThanOrEqual(f.input.top + 0.5);
      expect(Math.abs(f.input.top - f.label.bottom - 6), `${at} #${f.id} label to field 6px`).toBeLessThanOrEqual(1);
      expect(f.labelClipped, `${at} #${f.id} label clipped`).toBe(false);
      expect(Math.abs(f.input.height - 48), `${at} #${f.id} 48px high`).toBeLessThanOrEqual(0.5);
      expect(Math.abs(f.input.width - widths[0]), `${at} #${f.id} same width`).toBeLessThanOrEqual(1);
      expect(f.helpAndError, `${at} #${f.id} helper and error stacked`).toBe(false);
      if (f.type === 'password' || f.eye) {
        expect(f.eye, `${at} #${f.id} has an eye`).not.toBeNull();
        expect(f.eye.width, `${at} eye tap width`).toBeGreaterThanOrEqual(44);
        expect(f.eye.height, `${at} eye tap height`).toBeGreaterThanOrEqual(44);
        expect(f.eye.right, `${at} eye inside the field`).toBeLessThanOrEqual(f.input.right + 0.5);
        expect(f.eye.left, `${at} eye inside the field`).toBeGreaterThanOrEqual(f.input.left);
        const middle = (b) => b.top + b.height / 2;
        expect(Math.abs(middle(f.eye) - middle(f.input)), `${at} eye vertically centred`).toBeLessThanOrEqual(1);
      }
    }
    if (form.fields.length) {
      // Fields are the full width of the card (or form) they sit in.
      for (const f of form.fields) expect(Math.abs(f.input.width - f.room), `${at} #${f.id} full card width`).toBeLessThanOrEqual(1);
    }
    if (form.primary) {
      expect(Math.abs(form.primary.width - form.clientWidth), `${at} primary full width`).toBeLessThanOrEqual(1);
      for (const f of form.fields) expect(form.primary.top, `${at} primary at the bottom`).toBeGreaterThan(f.input.bottom);
    }
  }
}

async function open(page, path, css) {
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()); });
  const response = await page.goto(BACKEND + path);
  expect(response.status(), path).toBe(200);
  if (css) await page.addStyleTag({content: css});
  await page.evaluate(() => document.fonts.ready);
  return errors;
}

async function signIn(page) {
  // This test server runs without secure sign-in (AUTH_ENABLED=0): its sign-in is the seeded-member picker.
  const constants = await (await page.request.get(`${BACKEND}/__e2e/constants`)).json();
  const r = await page.request.post(`${BACKEND}/login/${constants.delete_check.member}`, {maxRedirects: 0});
  expect(r.status()).toBe(302);
}

const PAGES = [
  ['signin', '/__e2e/form/signin', false],
  ['signin-code', '/__e2e/form/signin-code', false],
  ['signup', '/signup', false],
  ['signup-hints', '/__e2e/form/signup-hints', false],
  ['verify-contact', '/__e2e/form/verify-contact', false],
  ['account-delete', '/account/delete', true],
];

for (const width of SIZES) {
  for (const [font, css] of FONTS) {
    test(`public forms at ${width}px, font ${font}%: labels on the field edge, one width, 48px, nothing clipped`, async ({page}) => {
      await page.setViewportSize({width, height: 800});
      for (const [name, path, needsSignIn] of PAGES) {
        if (needsSignIn) await signIn(page);
        const errors = await open(page, path, css);
        const m = await measure(page);
        check(m, `${name} ${width}px ${font}%`);
        expect(errors, name).toEqual([]);
        await page.screenshot({path: shotPath(`form-${name}-${width}-${font}.png`, 'public-pages'), fullPage: true});
      }
    });
  }
}

test('account delete: a wrong password shows one error under the field (own icon), the eye shows and hides', async ({page}) => {
  await page.setViewportSize({width: 360, height: 800});
  await signIn(page);
  await open(page, '/account/delete', FONTS[1][1]);
  const pw = page.locator('#delete-password');
  await expect(pw).toHaveAttribute('type', 'password');
  await page.getByRole('button', {name: 'Show password'}).click();
  await expect(pw).toHaveAttribute('type', 'text');
  await page.getByRole('button', {name: 'Hide password'}).click();
  await expect(pw).toHaveAttribute('type', 'password');
  await pw.fill('not the password');
  await page.getByRole('button', {name: 'Delete my account'}).click();
  const error = page.locator('#delete-password-error');
  await expect(error).toBeVisible();
  await expect(error.locator('svg.pf-error-icon')).toBeVisible();
  await expect(page.locator('.pf-error')).toHaveCount(1);
  await expect(page.locator('#delete-password')).toHaveAttribute('aria-invalid', 'true');
  expect(await error.evaluate((el) => getComputedStyle(el).color)).toBe('rgb(179, 38, 30)');
  check(await measure(page), 'account-delete error 360px 130%');
  await page.screenshot({path: shotPath('form-account-delete-error-360-130.png', 'public-pages'), fullPage: true});
  // Still signed in and nothing scheduled: the page offers the same form again.
  await expect(page.getByRole('heading', {name: 'Delete your account'})).toBeVisible();
});
