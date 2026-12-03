// dec3 phone fixes M (owner, 3 Dec): in popups and forms the checkbox and its text share ONE line: the box sits
// beside the first line of text (tops within 4 px), never above it, and the page has no sideways scroll, at 360 and
// 390 px. The Settings sheet's own checkbox row (app lock) and an avatar-consent style row are both measured.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

async function measure(page, row) {
  return row.evaluate((label) => {
    const box = label.querySelector('input[type=checkbox]').getBoundingClientRect();
    const range = document.createRange();
    const text = [...label.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
    range.selectNodeContents(text);
    const first = range.getClientRects()[0];
    return {boxTop: box.top, boxRight: box.right, boxW: box.width, textTop: first.top, textLeft: first.left, textH: first.height, rowH: label.getBoundingClientRect().height};
  });
}

for (const width of [360, 390]) {
  test(`checkbox and its text on one line in the Settings sheet and a consent row at ${width} px`, async ({page}) => {
    await page.setViewportSize({width, height: 800});
    await page.goto('/');
    await signInMember(page);
    await page.locator('#profile-settings').click();
    // the sheet's app-lock row shows on a phone only; the same markup is placed in the sheet to measure it
    await page.locator('.p-sheet').evaluate((s) => s.insertAdjacentHTML('beforeend',
      '<label class="check-row" id="zz-sheet-row"><input type="checkbox"> Lock DhaShu with fingerprint, face or device PIN when the app opens again later</label>' +
      '<label class="checkbox-row" id="zz-consent-row"><input type="checkbox"> I agree to send this selfie to OpenAI to generate two avatar options, and I have read how it is used.</label>'));
    for (const id of ['#zz-sheet-row', '#zz-consent-row']) {
      const m = await measure(page, page.locator(id));
      expect(Math.abs(m.boxTop - m.textTop), `${id} tops`).toBeLessThanOrEqual(4);
      expect(m.textLeft, `${id} text beside the box, not under it`).toBeGreaterThan(m.boxRight);
      expect(m.boxW, `${id} box size`).toBeGreaterThanOrEqual(18);
      expect(m.rowH, `${id} tap target`).toBeGreaterThanOrEqual(44);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
