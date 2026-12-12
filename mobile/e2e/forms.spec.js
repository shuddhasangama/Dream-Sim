import {openChemistryGroup} from './fixtures/chemistry.js';
// forms batch Parts A and B at 320/375/414 px: phone formatting, Next/Done order, the code
// that submits itself (paste too), auto-focus, clear button, counters, required markers, the
// first-error jump with a summary, and the password strength meter. Preview API only.
import {test, expect} from '@playwright/test';
import {MEMBER_PASSWORD, signInMember, signUpWithCode} from './fixtures/auth.js';

const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);

for (const width of [320, 375, 414]) {
  test.describe(`forms at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('sign-in: +91 phone formatting, Next moves to the password, Done signs in', async ({page}) => {
      await page.goto('/');
      const phone = page.getByLabel('Phone number', {exact: true});
      await phone.click();
      await page.keyboard.type('9876543210');
      await expect(phone).toHaveValue('98765 43210');
      await expect(phone).toHaveAttribute('inputmode', 'tel');
      await phone.fill('');
      await phone.evaluate((el) => { el.value = '+91-98765-43210'; el.dispatchEvent(new Event('input', {bubbles: true})); });   // a pasted shape
      await expect(phone).toHaveValue('98765 43210');
      await phone.press('Enter');                                                     // Next
      await expect(page.getByLabel('Password', {exact: true})).toBeFocused();
      await page.keyboard.type(MEMBER_PASSWORD);
      await page.keyboard.press('Enter');                                             // Done = submit
      await expect(page.locator('[data-ring]').first()).toBeVisible();
    });

    test('the code field: digits only, paste works, and it submits itself at 6 digits', async ({page}) => {
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await page.getByLabel('Phone number', {exact: true}).fill('9876543210');
      await page.getByRole('button', {name: 'Send SMS code'}).click();
      const code = page.getByLabel('Verification code');
      await expect(code).toHaveAttribute('autocomplete', 'one-time-code');
      await expect(code).toHaveAttribute('inputmode', 'numeric');
      await code.evaluate((el) => { el.value = '123 456'; el.dispatchEvent(new Event('input', {bubbles: true})); });   // pasted with a space
      await expect(code).toHaveCount(0);                                              // submitted by itself
    });

    test('report a problem: auto-focus, counter, required markers, first-error jump', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      await link(page, 'dhashu://settings');
      await page.locator('#settings-report').click();
      await expect(page.locator('#report-title')).toBeVisible();
      await expect.poll(() => page.evaluate(() => document.activeElement?.closest('#report-form') !== null)).toBe(true);   // the first empty required field
      const message = page.locator('#report-message');
      const counter = page.locator('#report-form .field-counter');
      await expect(counter).toHaveText(/^0 \/ \d+$/);
      await message.fill('The date screen did not load.');
      await expect(counter).toHaveText(/^29 \/ \d+$/);
      await expect(page.locator('#report-form .required, #report-form .required-mark').first()).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });

    test('a text field gets a Clear button that keeps the focus; passwords never do', async ({page}) => {
      await page.goto('/');
      await expect(page.locator('input[type=password] ~ .field-clear')).toHaveCount(0);
      await page.getByRole('button',{name:'Sign up',exact:true}).click();await signUpWithCode(page);
      await page.getByRole('button',{name:'Family',exact:true}).click();
      await page.getByRole('button',{name:'Continue to Stats'}).click();
      await page.getByRole('button',{name:'Continue to Chemistry'}).click();
      const own=page.locator('#custom-activity');
      await openChemistryGroup(page,own);
      await own.fill('Gardening');
      const clear = own.locator('xpath=following-sibling::button[@aria-label="Clear"]');
      await expect(clear).toBeVisible();
      const box = await clear.boundingBox();
      expect(box.height).toBeGreaterThanOrEqual(44);
      await clear.click();
      await expect(own).toHaveValue('');
      await expect(own).toBeFocused();
      await expect(page.locator('input[type=password] ~ .field-clear')).toHaveCount(0);
    });

    test('a required field left empty: inline error, a summary above the button, focus on it', async ({page}) => {
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign in', exact: true}).click();         // phone and password empty
      await expect(page.locator('#signin-form .form-error-summary')).toContainText(/Please fix 2 fields/);
      await expect(page.getByLabel('Phone number', {exact: true})).toBeFocused();
      await expect(page.locator('#signin-form .live-error').first()).toHaveText('This is required.');
      await page.getByLabel('Phone number', {exact: true}).fill('9876543210');
      await expect(page.getByLabel('Phone number', {exact: true})).toHaveValue('98765 43210');   // typed values kept
    });

    test('password strength meter with text labels and the server rules', async ({page}) => {
      await page.goto('/?passwordFlow=1');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await page.getByLabel('Phone number', {exact: true}).fill('9876543210');
      await page.getByRole('button', {name: 'Send SMS code'}).click();
      await page.getByLabel('Verification code').fill('123456');
      const password = page.locator('#password-form input[name=password]');
      await password.fill('Password@2026');
      await expect(page.locator('.password-meter')).toContainText('Not accepted');
      await expect(page.locator('.password-meter')).toContainText('Too common');
      await password.fill('a quiet morning by the river');
      await expect(page.locator('.password-meter .meter-label')).toHaveText(/Strong|Very strong/);
    });
  });
}
