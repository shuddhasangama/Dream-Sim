// speed-verify: screens open fast and repeat visits are instant.
// - first visit: the skeleton shows at once, content follows within budget;
// - repeat visit: the last copy shows immediately (no skeleton, no spinner, no bar) and a
//   quiet background request refreshes it;
// - Home's independent requests run in parallel; other tabs are prefetched when idle;
// - skeleton blocks sit where the real content lands (no big layout shift).
// Budgets have a margin for slow CI machines; the preview API answers locally.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const tabbar = (page) => page.locator('.p-tabbar');
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  window.__calls = [];
  // dec3 (owner-approved, 3 Dec): order is recorded with one sequence counter, not performance.now().
  // Chromium coarsens performance.now() (~100 µs), so two requests in the same tick could read as equal or
  // reversed and the parallel check flaked in CI. The counter gives the exact start/end order.
  window.__seq = 0;
  return async (path, method, ...rest) => {
    const call = {path, method, start: ++window.__seq};
    window.__calls.push(call);
    if (window.__slow && [].concat(window.__slow).some((x) => path.includes(x))) await new Promise((r) => setTimeout(r, window.__slowMs || 600));
    try { return await base(path, method, ...rest); } finally { call.end = ++window.__seq; }
  };
}`;
async function open(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript(() => {
    window.__skeletonSeen = 0;
    new MutationObserver(() => { if (document.querySelector('[data-skeleton]')) window.__skeletonSeen++; }).observe(document, {subtree: true, childList: true});
  });
  await page.goto('/');
}
const settled = (page) => page.waitForFunction(() => (document.querySelector('#app')?.dataset.busyIndicator || 'none') === 'none');

test('app start: the session check never holds the first screen back', async ({page}) => {
  const t = Date.now();
  await open(page);
  await expect(page.locator('#signin-form')).toBeVisible();
  expect(Date.now() - t).toBeLessThan(3000);
  const t2 = Date.now();
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  expect(Date.now() - t2).toBeLessThan(1500);                                  // Home after sign-in
});

test('Home loads its independent data in parallel, without an unused request', async ({page}) => {
  await open(page);
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await settled(page);
  const calls = await page.evaluate(() => window.__calls.map((c) => ({path: c.path, start: c.start, end: c.end})));
  // Home's first round: the first call of each independent read (later refreshes are not part of it).
  const seen = new Set();
  const homeRound = calls.filter((c) => /\/profile\/stats$|\/profile\/vision$|\/profile\/chemistry$|\/api\/v1\/week$/.test(c.path) && !seen.has(c.path) && seen.add(c.path));
  expect(homeRound.length).toBeGreaterThanOrEqual(3);
  const firstEnd = Math.min(...homeRound.map((c) => c.end));
  for (const c of homeRound) expect(c.start, `${c.path} starts before any Home request ends`).toBeLessThan(firstEnd);   // all in parallel
  expect(calls.filter((c) => c.path.endsWith('/auth/password/status'))).toHaveLength(0);  // the unused call is gone
});

for (const [tab, skeleton] of [['Reach', 'reach'], ['Week', 'week'], ['Guru', 'guru']]) {
  test(`${tab}: skeleton first, content within budget; repeat visit instant with a quiet refresh`, async ({page}) => {
    await open(page);
    await signInMember(page);
    await settled(page);
    await page.evaluate((s) => { window.__slow = s === 'reach' ? '/api/v1/reach' : s === 'week' ? '/api/v1/week' : '/guidance'; window.__slowMs = 600; }, skeleton);
    // First visit (the prefetch is still waiting for idle, so this is a real first load).
    let t = Date.now();
    await tabbar(page).getByRole('button', {name: tab}).click();
    await expect(page.locator(`[data-skeleton="${skeleton}"]`)).toBeVisible({timeout: 400});   // instant
    const sk = await page.locator(`[data-skeleton="${skeleton}"] [aria-hidden="true"] > *`).first().boundingBox();
    await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 3000});
    expect(Date.now() - t).toBeLessThan(1600);                                 // 600 ms of injected latency + margin
    const real = await page.locator('main.container > *:not(.toolbar)').first().boundingBox();
    expect(Math.abs(real.y - sk.y)).toBeLessThan(24);                          // the first block does not jump
    await settled(page);
    // Repeat visit: content immediately, no skeleton, no busy indicator; a quiet refresh runs.
    await tabbar(page).getByRole('button', {name: 'Home'}).click();
    await settled(page);
    const before = await page.evaluate(() => ({seen: window.__skeletonSeen, calls: window.__calls.length}));
    t = Date.now();
    await tabbar(page).getByRole('button', {name: tab}).click();
    await expect(page.locator('main.container > *:not(.toolbar)').first()).toBeVisible();
    expect(Date.now() - t).toBeLessThan(500);
    expect(await page.evaluate(() => (document.querySelector('#app')?.dataset.busyIndicator || 'none'))).toBe('none');
    await expect(page.locator('.busy-bar')).toBeHidden();
    await page.waitForTimeout(800);
    const after = await page.evaluate(() => ({seen: window.__skeletonSeen, calls: window.__calls.length}));
    expect(after.seen).toBe(before.seen);                                     // never a skeleton again
    expect(after.calls).toBeGreaterThan(before.calls);                        // refreshed in the background
  });
}

test('other tabs are prefetched when the app is idle, so their first visit needs no skeleton', async ({page}) => {
  await open(page);
  await signInMember(page);
  await settled(page);
  await expect.poll(() => page.evaluate(() => window.__calls.some((c) => c.path.endsWith('/guru/state'))), {timeout: 5000}).toBe(true);
  const seen = await page.evaluate(() => window.__skeletonSeen);
  await tabbar(page).getByRole('button', {name: 'Guru'}).click();
  await expect(page.locator('.guru-head, .p-guru-header')).toBeVisible({timeout: 500});
  expect(await page.evaluate(() => window.__skeletonSeen)).toBe(seen);
});

test('no artificial waits: transitions never delay content', async ({page}) => {
  await open(page);
  await signInMember(page);
  await settled(page);
  const durations = await page.evaluate(() => [...document.styleSheets].flatMap((s) => { try { return [...s.cssRules]; } catch { return []; } })
    .filter((r) => r.selectorText && /screen-(push|pop|fade)/.test(r.selectorText)).map((r) => r.style.animationDuration || r.style.animation));
  expect(durations.length).toBeGreaterThan(0);
  const main = (await import('node:fs')).readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
  expect(main).not.toMatch(/setTimeout\([^)]*render\(\)[^)]*,\s*[1-9]\d{2,}/);       // no delayed first render
});

// Add-on 1: the skeleton's blocks sit where the loaded screen's main blocks land, at every width.
for (const width of [320, 375, 414]) {
  test(`skeletons match the loaded layout at ${width} px (no big layout shift)`, async ({page}) => {
    await page.setViewportSize({width, height: 800});
    await open(page);
    await signInMember(page);
    await settled(page);
    for (const [tab, key] of [['Reach', 'reach'], ['Week', 'week'], ['Guru', 'guru']]) {
      // every tab's request is slow for the whole test, so a background prefetch can never fill the next tab first
      await page.evaluate(() => { window.__slow = ['/api/v1/reach', '/api/v1/week', '/guidance', '/guru/state']; window.__slowMs = 700; });
      await tabbar(page).getByRole('button', {name: tab}).click();
      const sk = page.locator(`[data-skeleton="${key}"]`);
      await expect(sk).toBeVisible();
      const skBlocks = await sk.evaluate((el) => [...el.querySelectorAll('[aria-hidden="true"] > *')].slice(0, 2).map((b) => { const r = b.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width}; }));
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 4000});
      const real = await page.evaluate(() => [...document.querySelector('main.container').children].filter((c) => !c.classList.contains('toolbar') && c.getBoundingClientRect().height > 0).slice(0, 1).map((b) => { const r = b.getBoundingClientRect(); return {top: r.top, left: r.left, width: r.width}; }));
      expect(Math.abs(real[0].top - skBlocks[0].top), `${tab} first block top at ${width}px`).toBeLessThan(24);
      expect(Math.abs(real[0].left - skBlocks[0].left), `${tab} left edge at ${width}px`).toBeLessThan(8);
      expect(skBlocks[0].width, `${tab} skeleton fits ${width}px`).toBeLessThanOrEqual(width);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);   // no sideways scroll
      await tabbar(page).getByRole('button', {name: 'Home'}).click();
      await settled(page);
    }
  });
}
