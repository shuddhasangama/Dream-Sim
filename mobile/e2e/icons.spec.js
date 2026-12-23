// Owner icon rule (1 Dec): (1) no screen shows emoji or the old symbol icons as icons (the rendered
// text of every main screen and sign-up step is scanned); every icon is our SVG; icon-only buttons
// have an accessible name. (2) The icon set sheet for the report: every icon, normal and filled
// (selected), on light and dark, at 24 px.
import {test, expect} from '@playwright/test';
import {signUpWithCode, signInMember} from './fixtures/auth.js';

test.use({viewport: {width: 375, height: 812}});
const OLD = /[✓✔✕✗⚠⏳⏸✅⛔⚪✉★↗\u{1F512}\u{1F44D}\u{1F44E}⭐]|\p{Extended_Pictographic}/u;
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
async function scan(page, name) {
  await page.waitForFunction(() => !document.querySelector('[data-skeleton]'), null, {timeout: 6000}).catch(() => {});
  await page.waitForTimeout(250);
  const found = await page.evaluate((src) => {
    const re = new RegExp(src, 'u'), out = [];
    const walker = document.createTreeWalker(document.querySelector('#app'), NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) { const t = walker.currentNode.textContent; if (re.test(t)) out.push(t.trim().slice(0, 40)); }
    const slots = [...document.querySelectorAll('i[data-icon]')].filter((i) => !i.querySelector('svg')).map((i) => 'empty icon slot: ' + i.dataset.icon);
    const unnamed = [...document.querySelectorAll('#app button')].filter((b) => !b.textContent.trim() && !b.getAttribute('aria-label') && b.getBoundingClientRect().width > 0)
      .map((b) => 'icon-only button without a name: ' + b.outerHTML.slice(0, 60));
    return [...out, ...slots, ...unnamed];
  }, OLD.source);
  expect(found, `${name}: ${found.join(' | ')}`).toEqual([]);
}

test('no emoji or old symbol icons on any screen; every icon is our SVG; icon buttons are named', async ({page}) => {
  await page.goto('/');
  await scan(page, 'sign-in');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
  await scan(page, 'sign-up Vision');
  await page.getByRole('button', {name: 'Family', exact: true}).click();
  await page.getByRole('button', {name: 'Continue to Stats'}).click();
  await scan(page, 'sign-up Stats');
  await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
  await scan(page, 'sign-up Chemistry');
  await page.getByRole('button', {name: 'Continue to Verification'}).click();
  await scan(page, 'sign-up Verification');
  await expect(page.locator('#verification-steps')).toBeVisible();
  await expect(page.locator('.verify-step svg.icon:visible').first()).toBeVisible();          // the stepper uses our icons
  const member = await page.context().newPage();
  await member.goto('/');
  await signInMember(member);
  await member.locator('[data-ring]').first().waitFor();
  await scan(member, 'Home');
  for (const key of ['reach', 'week', 'guru', 'stats', 'chemistry', 'verify', 'settings']) {
    await link(member, 'dhashu://' + key);
    await scan(member, key);
  }
});

test('icon set sheet: every icon, normal and selected, light and dark', async ({page}) => {
  await page.setViewportSize({width: 900, height: 700});
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async () => {
    const {icon, ICONS} = await import('/src/icons.js');
    const cell = (name, filled) => `<figure style="margin:0;display:grid;justify-items:center;gap:6px;width:92px;font:12px/1.2 'DM Sans',sans-serif"><span style="font-size:22px;line-height:0">${icon(name, {filled, size: 24})}</span><figcaption>${name}${filled ? ' · on' : ''}</figcaption></figure>`;
    const panel = (theme) => `<section style="padding:20px;border-radius:14px;background:var(${theme === 'light' ? '--brand-warm-white' : '--brand-charcoal'});color:var(${theme === 'light' ? '--brand-charcoal' : '--brand-warm-white'});--icon-cut:var(${theme === 'light' ? '--brand-warm-white' : '--brand-charcoal'})">
      <h2 style="margin:0 0 12px;font:600 15px 'DM Sans',sans-serif">DhaShu icon set · ${theme}</h2>
      <div style="display:flex;flex-wrap:wrap;gap:14px">${ICONS.map((n) => cell(n, false)).join('')}</div>
      <div style="display:flex;flex-wrap:wrap;gap:14px;margin-top:14px;color:var(${theme === 'light' ? '--brand-terracotta' : '--brand-clay'})">${ICONS.map((n) => cell(n, true)).join('')}</div></section>`;
    document.querySelector('#app').innerHTML = `<main style="display:grid;gap:16px;padding:16px">${panel('light')}${panel('dark')}</main>`;
  });
  expect(await page.locator('svg.icon').count()).toBeGreaterThan(90);
  await page.screenshot({path: '../dev-reports/final/screens/icon-set.png', fullPage: true});
});
