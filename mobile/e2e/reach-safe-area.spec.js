import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test.use({reducedMotion: 'reduce'});

async function openFilter(page, key) {
  await page.goto('/');
  await signInMember(page);
  await page.locator('.p-tabbar').getByRole('button', {name:'Reach', exact:true}).click();
  await page.locator('.reach-filter-review > summary').click();
  await page.locator(`[data-chip="${key}"] .chip-more`).click();
  const sheet = page.locator('.reach-sheet');
  await expect(sheet).toBeVisible();
  return sheet;
}

// Visibility alone passes for controls painted behind the sticky footer.
// Test their centres before Playwright can auto-scroll them into view.
async function unobstructed(locator) {
  await expect(locator).toBeVisible();
  expect(await locator.evaluate(el => {
    const r = el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
  })).toBe(true);
}

for (const [width,height] of [[568,320], [640,320], [800,360], [844,390], [768,1024]]) {
  test(`Age shows Any and Done together at ${width}x${height}`, async ({page}) => {
    await page.setViewportSize({width,height});
    const sheet = await openFilter(page, 'age');
    const toggle = sheet.getByRole('switch');
    const done = sheet.locator('[data-sheet-apply]');
    await unobstructed(toggle);
    await unobstructed(done);
    await toggle.click();
    await expect(toggle).toBeChecked();
    await toggle.click();
    await expect(toggle).not.toBeChecked();
    await expect(sheet.locator('[data-readout]')).toHaveText('27–42 yrs');
    await done.click();
    await expect(sheet).toHaveCount(0);
  });
}

test('Distance shortcuts and Apply remain reachable after rotation and larger text', async ({page}) => {
  await page.setViewportSize({width:360,height:800});
  const sheet = await openFilter(page, 'distance_km');
  await page.addStyleTag({content:'html{font-size:130%}'});
  await page.setViewportSize({width:640,height:320});
  await sheet.getByRole('button', {name:'100 km', exact:true}).click();
  const apply = sheet.getByRole('button', {name:'Apply'});
  await sheet.evaluate(el => { el.scrollTop = el.scrollHeight; });
  await unobstructed(apply);
  expect(await sheet.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await apply.click();
  await expect(sheet).toHaveCount(0);
  await expect(page.locator('[data-chip="distance_km"]')).toContainText('100 km');
});

test('Age reserves the system bar once and clears a side cutout on rotation', async ({page,browserName}) => {
  test.skip(browserName !== 'chromium', 'Nonzero safe-area emulation uses the Chrome DevTools Protocol');
  const cdp = await page.context().newCDPSession(page);
  await page.setViewportSize({width:360,height:800});
  const sheet = await openFilter(page, 'age');
  const done = sheet.locator('[data-sheet-apply]');
  for (const bottom of [0,24,48]) {
    await cdp.send('Emulation.setSafeAreaInsetsOverride', {insets:{top:32,bottom}});
    await expect.poll(() => done.evaluate(el => innerHeight - el.getBoundingClientRect().bottom)).toBe(bottom + 12);
    await unobstructed(done);
  }
  await page.setViewportSize({width:568,height:320});
  await cdp.send('Emulation.setSafeAreaInsetsOverride', {insets:{top:24,left:48,right:48,bottom:20}});
  await expect.poll(() => sheet.evaluate(el => el.getBoundingClientRect().left)).toBeGreaterThanOrEqual(48);
  expect((await sheet.boundingBox()).width).toBeLessThanOrEqual(472);
  await unobstructed(sheet.getByRole('switch'));
  await unobstructed(done);
});
