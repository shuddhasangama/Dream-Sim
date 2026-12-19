// vis-vision: the Together plan as four selectable rows (icon, label, short description, a
// clear selection marker), Custom always visible, the follow-up beside the chosen row, the
// Custom rules kept, and the same rows in signup and the Home Vision editor. 320/375/414 px.
import {test, expect} from '@playwright/test';
import {signInMember, signUpWithCode} from './fixtures/auth.js';

const SHOTS = '../dev-reports/payments-verify/screens/';
const ROWS = ['Family', '2together', 'Travel together', 'Customise your plan'];

for (const width of [320, 375, 414]) {
  test.describe(`vision plan rows at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('signup: four rows with icon, label, description and one selection marker', async ({page}) => {
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await signUpWithCode(page);
      const rows = page.locator('.plan-row');
      await expect(rows).toHaveCount(4);
      for (const [i, name] of ROWS.entries()) {
        const row = page.getByRole('button', {name, exact: true});
        await expect(row).toBeVisible();                                         // Custom always visible
        await expect(rows.nth(i).locator('.plan-icon')).toHaveCount(1);
        await expect(rows.nth(i).locator('.plan-row-desc')).not.toBeEmpty();
        const box = await row.boundingBox();
        expect(box.height).toBeGreaterThanOrEqual(44);
        expect(box.x).toBeGreaterThanOrEqual(0);
        expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
      }
      await expect(page.locator('.plan-row.is-selected')).toHaveCount(0);
      await page.getByRole('button', {name: 'Family', exact: true}).click();
      await expect(page.locator('[data-signup-plan="grow"]')).toHaveAttribute('aria-pressed', 'true');
      await expect(page.locator('[data-signup-choice][value="Physical"]')).toBeChecked();
      const ticks=await page.locator('.signup-focus-choices label:has(input:checked)').evaluateAll(labels=>labels.map(label=>{
        const tick=getComputedStyle(label,'::before');
        return [tick.content,tick.backgroundColor,tick.color,getComputedStyle(label).backgroundColor];
      }));
      expect(ticks).toHaveLength(2);
      expect(ticks[0][0]).toContain('✓');
      expect(ticks[1]).toEqual(ticks[0]);
      await expect(page.locator('[data-explainer=how-vision] ~ .signup-vision')).toHaveCount(1);
      await page.locator('[data-signup-choice][value="Physical"]').uncheck();
      await expect(page.locator('[data-signup-choice][value="Physical"]')).not.toBeChecked();
      await expect(page.locator('.plan-row.is-selected .plan-check')).toHaveCount(1);
      await expect(page.locator('.plan-row-wrap.is-selected .plan-follow-up')).toContainText('emotional intimacy');
      await page.getByRole('button', {name: 'Customise your plan', exact: true}).click();
      await expect(page.locator('[data-signup-plan="custom"]')).toHaveAttribute('aria-pressed', 'true');
      await expect(page.locator('.signup-own-pillars')).toHaveCount(0);
      await expect(page.locator('.plan-row.is-selected')).toHaveCount(1);
      await expect(page.locator('.plan-row-wrap.is-selected .plan-follow-up')).toContainText('at least one of Kids, Cohabitate or Travel');
      await expect(page.locator('.plan-row-wrap.is-selected .plan-follow-up')).toContainText('optional on Custom');
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: `${SHOTS}vision-rows-signup-${width}.png`, fullPage: true});
    });

    test('Home Vision editor shows the same rows with the current plan marked', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://vision'})));
      await expect(page.locator('#p-close-editor')).toHaveAttribute('aria-expanded','true');
      const rows = page.locator('.plan-row');
      await expect(rows.first()).toBeVisible();
      await expect(page.locator('[data-editor-body=vision] > [data-explainer=how-vision]:last-child')).toHaveCount(1);
      for(const row of await rows.all())await expect(row).toBeDisabled();
      await expect(rows).toHaveCount(4);
      await expect(page.locator('.plan-row.is-selected')).toHaveCount(1);
      expect(await page.locator('.plan-row-label').allInnerTexts()).toEqual(ROWS);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: `${SHOTS}vision-rows-home-${width}.png`, fullPage: true});
    });
  });
}
