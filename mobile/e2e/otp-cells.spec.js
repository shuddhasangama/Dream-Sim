// quick-fixes item 12 (owner, 2 Dec phone test): typed code digits drifted out of the drawn boxes (one input,
// gradient boxes at 16.66 % steps, letter-spacing in em). Now real cells: every digit's glyph box must lie inside
// its own cell at 320 / 375 / 414 px, at normal size and at font scale 1.3, on the sign-up code screen and the
// code screen used to set or change a password. Paste with a space still works; nothing scrolls sideways.
import {test, expect} from '@playwright/test';
import {MEMBER_PHONE, openCodeSignIn} from './fixtures/auth.js';

async function toSignupCode(page) {
  await page.goto('/');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await page.getByLabel('Phone number', {exact: true}).fill(MEMBER_PHONE);
  await page.getByRole('button', {name: 'Send SMS code'}).click();
}
async function toPasswordCode(page) {   // "First password / forgot password? Use a code": the change-password route
  await page.goto('/');
  await openCodeSignIn(page);
  await page.getByRole('button', {name: 'Send recovery code'}).click();
}

async function digitsInsideCells(page) {
  return page.evaluate(() => [...document.querySelectorAll('.otp-cell.is-filled')].map((cell) => {
    const range = document.createRange(); range.selectNodeContents(cell);
    const g = range.getBoundingClientRect(), c = cell.getBoundingClientRect();
    return {inside: g.left >= c.left - 0.5 && g.right <= c.right + 0.5 && g.top >= c.top - 0.5 && g.bottom <= c.bottom + 0.5, digit: cell.textContent, cellH: c.height};
  }));
}

for (const [screen, open] of [['sign-up code', toSignupCode], ['set / change password code', toPasswordCode]]) {
  for (const width of [320, 375, 414]) {
    for (const scale of [1, 1.3]) {
      test(`${screen} at ${width} px, font scale ${scale}: each digit sits inside its own cell`, async ({page}) => {
        await page.setViewportSize({width, height: 760});
        await open(page);
        if (scale !== 1) await page.addStyleTag({content: `html{font-size:${scale * 100}%}`});
        const code = page.getByLabel('Verification code');
        await expect(code).toHaveAttribute('autocomplete', 'one-time-code');
        await expect(page.locator('.otp-cell')).toHaveCount(6);
        await code.focus();
        await page.keyboard.type('12345');                                    // 5 digits: the 6th would submit
        await expect(page.locator('.otp-cell.is-filled')).toHaveCount(5);
        await expect(page.locator('.otp-cell.is-active')).toHaveCount(1);
        const cells = await digitsInsideCells(page);
        expect(cells.map((c) => c.digit).join('')).toBe('12345');
        for (const c of cells) { expect(c.inside, `digit ${c.digit}`).toBe(true); expect(c.cellH).toBeGreaterThanOrEqual(44); }
        await page.keyboard.press('Backspace');
        await expect(page.locator('.otp-cell.is-filled')).toHaveCount(4);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        await page.screenshot({path: test.info().outputPath(`otp-${width}-${scale}.png`)});
      });
    }
  }
}

test('tapping a cell focuses the code; a pasted "123 456" fills all six and submits as before', async ({page}) => {
  await page.setViewportSize({width: 360, height: 760});
  await toSignupCode(page);
  const cell = await page.locator('.otp-cell').nth(3).boundingBox();            // a finger tap on the 4th cell (the input lies over the cells)
  await page.mouse.click(cell.x + cell.width / 2, cell.y + cell.height / 2);
  expect(await page.evaluate(() => document.activeElement?.id)).toBe('credential');
  const code = page.getByLabel('Verification code');
  await code.evaluate((el) => { el.value = '123 456'; el.dispatchEvent(new Event('input', {bubbles: true})); });
  await expect(code).toHaveCount(0);                                          // forms A2 unchanged: a complete code submits itself
});

test('reduced motion: the error shake is off', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await toSignupCode(page);
  await page.locator('.otp').evaluate((w) => w.classList.add('is-error'));
  expect(await page.locator('.otp-cells').evaluate((e) => getComputedStyle(e).animationName)).toBe('none');
});
