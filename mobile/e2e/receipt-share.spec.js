// quick-fixes item 10 (owner, 2 Dec): Settings › Payments › a receipt › Share makes an image of the receipt.
// Web preview at 360 px: with file sharing the browser's share gets a PNG; without it the PNG downloads;
// closing the sheet is silent; a real failure shows a calm note with "Download instead" (no red error).
// The preview API answers payments; no gateway or share service is called.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: o[path], error: null}};
    return base(path, method, ...rest);
  };
}`;
const HISTORY = [{id: 'a'.repeat(32), product: 'verification', label: 'Verification', amount: 199900, currency: 'INR', date: 1796000000, status: 'paid', status_label: 'Paid', test_payment: true, receipt: true}];

async function openReceipt(page, shareMode) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript(({history, shareMode}) => {
    window.__override = {}; window.__payHistory = history; window.__shared = [];
    // The browser's share support, as each test needs it (headless Chromium has none by default).
    if (shareMode === 'none') { Object.defineProperty(navigator, 'canShare', {value: undefined, configurable: true}); Object.defineProperty(navigator, 'share', {value: undefined, configurable: true}); }
    else {
      Object.defineProperty(navigator, 'canShare', {value: (d) => !!d?.files?.length, configurable: true});
      Object.defineProperty(navigator, 'share', {configurable: true, value: async (d) => {
        await new Promise((r) => setTimeout(r, 150));
        if (shareMode === 'cancel') { const e = new Error('Share canceled'); e.name = 'AbortError'; throw e; }
        if (shareMode === 'broken') throw new Error('Share failed: NotAllowedError');
        window.__shared.push({title: d.title, name: d.files[0].name, type: d.files[0].type, size: d.files[0].size});
      }});
    }
  }, {history: HISTORY, shareMode});
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://settings'})));
  await page.locator('#settings-payments').click();
  await page.locator('[data-receipt]').first().click();
  await expect(page.locator('#receipt-title')).toContainText('DS-');
}

test.describe('Share receipt at 360 px', () => {
  test.use({viewport: {width: 360, height: 760}});

  test('the button: our share icon, 44 px, fits the screen; the browser share gets a PNG', async ({page}) => {
    await openReceipt(page, 'files');
    const share = page.locator('#receipt-share');                                    // its name is "Preparing…" while busy
    await expect(share).toHaveAccessibleName('Share receipt');
    await expect(share.locator('svg')).toHaveCount(1);                              // our icon, hydrated
    const box = await share.boundingBox();
    expect(box.height).toBeGreaterThanOrEqual(44); expect(box.x + box.width).toBeLessThanOrEqual(361);
    await share.click();
    await expect(share).toHaveAttribute('aria-busy', 'true');                         // "Preparing…"
    await expect(share).toContainText('Preparing…');
    await expect(share).not.toHaveAttribute('aria-busy', 'true');
    const shared = await page.evaluate(() => window.__shared);
    expect(shared).toHaveLength(1);
    expect(shared[0].type).toBe('image/png'); expect(shared[0].size).toBeGreaterThan(1000);
    expect(shared[0].name).toMatch(/^dhashu-receipt-DS-[A-Z0-9]+\.png$/);
    expect(shared[0].title).toMatch(/^DhaShu receipt DS-/);
    await expect(page.locator('#receipt-share-note')).toBeHidden();
  });

  test('no file sharing in this browser: the PNG downloads', async ({page}) => {
    await openReceipt(page, 'none');
    const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name: 'Share receipt'}).click()]);
    expect(download.suggestedFilename()).toMatch(/^dhashu-receipt-DS-[A-Z0-9]+\.png$/);
  });

  test('closing the share sheet is silent', async ({page}) => {
    await openReceipt(page, 'cancel');
    await page.getByRole('button', {name: 'Share receipt'}).click();
    await expect(page.getByRole('button', {name: 'Share receipt'})).not.toHaveAttribute('aria-busy', 'true');
    await expect(page.locator('#receipt-share-note')).toBeHidden();
    await expect(page.locator('.notice.is-error, [role="alert"]:visible')).toHaveCount(0);
  });

  test('a real failure: a calm note with Download instead, never a red error', async ({page}) => {
    await openReceipt(page, 'broken');
    await page.getByRole('button', {name: 'Share receipt'}).click();
    const note = page.locator('#receipt-share-note');
    await expect(note).toBeVisible();
    await expect(note).toContainText("Couldn't open sharing on this phone.");
    await expect(page.locator('.notice.is-error')).toHaveCount(0);
    const instead = note.getByRole('button', {name: 'Download instead'});
    expect((await instead.boundingBox()).height).toBeGreaterThanOrEqual(44);
    const [download] = await Promise.all([page.waitForEvent('download'), instead.click()]);
    expect(download.suggestedFilename()).toMatch(/\.png$/);
    await expect(note).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
});
