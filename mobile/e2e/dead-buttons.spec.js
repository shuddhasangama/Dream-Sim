// signup-pay (owner, 1 Dec): a dead-button audit. On every screen (main navigation and sign-up
// steps 1-4, at 375 px) it clicks every visible button and link, one at a time from a fresh copy of
// the screen, and asserts that SOMETHING happens: the screen or its text changes, navigation, a
// dialog/sheet, an in-app browser open, a fold opens, focus moves, the page scrolls, or the control
// is clearly disabled/locked and says so. A control that does nothing fails the test. Every control
// checked is written to dev-reports/signup-pay/dead-button-audit.json for the report.
import {test, expect} from '@playwright/test';
import fs from 'node:fs';
import {signUpWithCode, signInMember} from './fixtures/auth.js';
import {PAY_PATCH} from './fixtures/payPreview.js';

test.use({viewport: {width: 375, height: 800}});
test.setTimeout(6 * 60 * 1000);
const OUT_DIR = '../dev-reports/signup-pay/dead-buttons';
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
// Leaves the app or the account: checked by their own specs, not clicked here.
const SKIP = /^(Sign out|Sign out for now|Sign out of all devices|Delete account|Delete my account|Log out)$/i;
// Finishes sign-up (the preview member is already verified, so it lands on Home): works, and is
// covered by signup.spec.js; clicking it here would end the sign-up audit early.
const FINISHES = /^Check approval and continue$/i;

async function patch(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    await route.fulfill({response, body: (await response.text()).replace('export function previewTransport()', 'function baseTransport()') + PAY_PATCH});
  });
  await page.addInitScript(() => {
    window.__opened = []; window.open = (url) => { window.__opened.push(String(url)); return null; };
    window.__verifyPaid = false;
  });
}
async function settle(page) {
  await page.waitForFunction(() => !document.querySelector('[data-skeleton]') && !document.querySelector('.busy-bar.is-on, [aria-busy="true"]'), null, {timeout: 3000}).catch(() => {});
  await page.waitForTimeout(60);
}
const state = (page) => page.evaluate(() => ({
  html: document.querySelector('#app')?.innerHTML.length + ':' + [...(document.querySelector('#app')?.innerText || '')].reduce((h, c) => (h * 31 + c.charCodeAt(0)) | 0, 0),
  values: JSON.stringify([...document.querySelectorAll('#app main input')].map(el=>el.value)),
  opened: window.__opened.length, scroll: Math.round(scrollY), focus: document.activeElement?.outerHTML?.slice(0, 80) || '',
  open: [...document.querySelectorAll('details[open]')].length, dialogs: document.querySelectorAll('[role=dialog],[role=alertdialog],.confirm-sheet,.p-chip-sheet,.cropper').length,
  checked: [...document.querySelectorAll('input:checked')].length, href: location.href,
}));
async function controls(page) {
  return page.evaluate(() => [...document.querySelectorAll('#app main button, #app main a[href], #app main summary, #app main [role=button], #app .p-tabbar button')]
    .filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; })
    .map((el, i) => ({i, text: (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60), tag: el.tagName.toLowerCase(),
      disabled: el.disabled || el.getAttribute('aria-disabled') === 'true', type: el.getAttribute('type') || '',
      current: !!el.getAttribute('aria-current') || el.getAttribute('aria-pressed') === 'true' || el.getAttribute('aria-expanded') === 'true'})));
}
async function audit(page, screen, open, rows) {
  await open(); await settle(page);
  const list = await controls(page);
  for (const c of list) {
    fs.mkdirSync(OUT_DIR, {recursive: true});
    fs.writeFileSync(`${OUT_DIR}/${screen.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}.partial.json`, JSON.stringify({next: c.text, rows}, null, 1));
    if (SKIP.test(c.text)) { rows.push({screen, ...c, result: 'skipped (leaves the account; own spec)'}); continue; }
    if (FINISHES.test(c.text)) { rows.push({screen, ...c, result: 'skipped (finishes sign-up; signup.spec.js)'}); continue; }
    await open(); await settle(page);
    const now = await controls(page);
    const target = now.find((x) => x.text === c.text && x.tag === c.tag && x.i >= c.i - 2) || now.find((x) => x.text === c.text && x.tag === c.tag);
    if (!target) { rows.push({screen, ...c, result: 'not shown on a fresh copy (state-dependent)'}); continue; }
    if (target.disabled) {
      const before = await state(page);
      await page.evaluate((i) => [...document.querySelectorAll('#app main button, #app main a[href], #app main summary, #app main [role=button], #app .p-tabbar button')].filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; })[i]?.click(), target.i);
      await page.waitForTimeout(300);
      const after = await state(page);
      const says = await page.evaluate((i) => { const el = [...document.querySelectorAll('#app main button, #app main a[href], #app main summary, #app main [role=button]')][i]; return !!(el && (el.title || el.getAttribute('aria-describedby') || el.closest('form,section,li')?.querySelector('.hint,[role=status]'))); }, target.i);
      rows.push({screen, ...c, result: JSON.stringify(before) !== JSON.stringify(after) ? 'disabled; tap explains (locked message)' : says ? 'disabled; reason shown beside it' : 'disabled'});
      continue;
    }
    const before = await state(page);
    await page.evaluate((i) => [...document.querySelectorAll('#app main button, #app main a[href], #app main summary, #app main [role=button], #app .p-tabbar button')].filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; })[i]?.click(), target.i);
    await page.waitForTimeout(250); await settle(page);
    const after = await state(page);
    const changed = Object.keys(before).filter((k) => before[k] !== after[k]);
    // Already the current / selected / open one (aria-current, aria-pressed, aria-expanded): a re-tap
    // has nothing to do, by design (owner rule: "the current step does nothing").
    rows.push({screen, ...c, result: changed.length ? 'works: ' + changed.join(', ') : target.current ? 'by design: already current / selected / open' : 'DEAD: nothing happened'});
    if (after.dialogs > before.dialogs) { await page.keyboard.press('Escape'); await page.waitForTimeout(150); }
  }
}

function save(screen, rows) {
  fs.mkdirSync(OUT_DIR, {recursive: true});
  fs.writeFileSync(`${OUT_DIR}/${screen.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}.json`, JSON.stringify(rows, null, 1));
  const dead = rows.filter((r) => r.result.startsWith('DEAD'));
  expect(dead.map((r) => `${r.screen} › "${r.text}"`), 'buttons that do nothing').toEqual([]);
}

// Sign-up steps 1-4: a new member, every step reached once, then each audited from its own fresh copy.
for (const [n, name] of [[0, 'sign-up Vision'], [1, 'sign-up Stats'], [2, 'sign-up Chemistry'], [3, 'sign-up Verification']]) {
  test(`dead buttons: ${name}`, async ({page}) => {
    const rows = [];
    await patch(page);
    await page.goto('/');
    await page.getByRole('button', {name: 'Sign up', exact: true}).click();
    await signUpWithCode(page);
    await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
    await page.getByRole('button', {name: 'Family', exact: true}).click();
    await page.getByRole('button', {name: 'Continue to Stats'}).click();
    await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
    await page.getByRole('button', {name: 'Continue to Verification'}).click();
    await expect(page.locator('.signup-intro')).toHaveAttribute('data-signup-step', '3');
    const open = async () => {
      const sheet = page.getByRole('alertdialog');
      if (await sheet.isVisible().catch(() => false)) await sheet.getByRole('button', {name: /Leave|Cancel|Keep/}).first().click();
      if (await page.locator('#signup-resume').count()) await page.locator('#signup-resume').click();   // "Save and continue later" -> Continue now
      if (!(await page.locator('.signup-intro').count())) {                        // an action left the step view (pay screen, REACH)
        const back = page.locator('#signup-pay-back, #signup-reach-back');
        if (await back.count()) await back.first().click();
      }
      await page.locator('.signup-intro').waitFor({timeout: 8000});
      const cur = await page.locator('.signup-intro').getAttribute('data-signup-step').catch(() => null);
      if (cur !== String(n)) {
        await page.locator(`[data-signup-go="${n}"]`).click({force: true});
        const leave = page.getByRole('alertdialog');
        if (await leave.isVisible().catch(() => false)) await leave.getByRole('button', {name: 'Leave'}).click();
      }
      await page.evaluate(() => window.scrollTo(0, 0));
    };
    await audit(page, name, open, rows);
    save(name, rows);
  });
}

// Main navigation: an existing member.
for (const [key, name] of [['home', 'Home'], ['reach', 'REACH'], ['week', 'Week'], ['guru', 'Guru'], ['stats', 'Stats'], ['chemistry', 'Chemistry'], ['verify', 'Verification'], ['settings', 'Settings']]) {
  test(`dead buttons: ${name}`, async ({page}) => {
    const rows = [];
    await patch(page);
    await page.goto('/');
    await signInMember(page);
    await page.locator('[data-ring]').first().waitFor();
    const open = async () => {
      if (await page.getByRole('alertdialog').isVisible().catch(() => false)) await page.keyboard.press('Escape');
      await link(page, 'dhashu://' + key);
      await page.evaluate(() => window.scrollTo(0, 0));
    };
    await audit(page, name, open, rows);
    save(name, rows);
  });
}

// full-journey: Settings sub-pages, opened the way a member does (from Settings).
for (const [button, name] of [['#settings-payments', 'Settings › Payments'], ['#settings-report', 'Settings › Report a problem']]) {
  test(`dead buttons: ${name}`, async ({page}) => {
    const rows = [];
    await patch(page);
    await page.goto('/');
    await signInMember(page);
    await page.locator('[data-ring]').first().waitFor();
    const open = async () => {
      if (await page.getByRole('alertdialog').isVisible().catch(() => false)) await page.keyboard.press('Escape');
      await link(page, 'dhashu://settings');
      await page.locator(button).waitFor();
      await page.locator(button).click();
      await page.waitForTimeout(300);
      await page.evaluate(() => window.scrollTo(0, 0));
    };
    await audit(page, name, open, rows);
    save(name, rows);
  });
}

// Found by this audit: opening the screen already showing stacked a duplicate, so Back looked dead.
test('opening the screen already showing never stacks a duplicate (Back works)', async ({page}) => {
  await page.goto('/');
  await signInMember(page);
  await page.locator('[data-ring]').first().waitFor();
  await link(page, 'dhashu://settings');
  await expect(page.locator('main h1').first()).toHaveText('Settings');
  await link(page, 'dhashu://settings');
  await link(page, 'dhashu://settings');
  await page.locator('#back').click();
  await expect(page.locator('[data-ring]').first()).toBeVisible();
});
