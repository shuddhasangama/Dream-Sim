// Same fixed plans in signup and Home at 320, 375 and 414 px.
import {test, expect} from '@playwright/test';
import {signInMember, signUpWithCode} from './fixtures/auth.js';

const SHOTS = '../dev-reports/payments-verify/screens/';
const ROWS = ['Family', '2together', 'Travel together', 'Custom together'];

for (const width of [320, 375, 414]) {
  test.describe(`vision plan rows at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('signup: four rows with icon, label and one selection marker', async ({page}) => {
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await signUpWithCode(page);
      const rows = page.locator('.plan-row');
      await expect(rows).toHaveCount(4);
      for (const [i, name] of ROWS.entries()) {
        const row = page.getByRole('button', {name, exact: true});
        await expect(row).toBeVisible();                                         // Custom always visible
        await expect(rows.nth(i).locator('.plan-icon')).toHaveCount(1);
        await expect(rows.nth(i).locator('.plan-row-desc')).toHaveCount(0);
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
      await expect(page.locator('.signup-vision input:enabled')).toHaveCount(0);
      await expect(page.locator('.plan-row.is-selected .plan-check')).toHaveCount(1);
      await expect(page.locator('.plan-follow-up')).toHaveCount(0);
      await page.getByRole('button', {name: 'Custom together', exact: true}).click();
      await expect(page.locator('.plan-follow-up')).toHaveCount(0);
      await page.locator('[data-signup-pillar="Kids"]').check();
      await page.locator('[data-signup-choice][value="Physical"]').check();
      await expect(page.locator('[data-signup-plan=custom]')).toHaveAttribute('aria-pressed','true');
      await expect(page.locator('[data-signup-choice][value="Physical"]')).toBeChecked();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: `${SHOTS}vision-rows-signup-${width}.png`, fullPage: true});
    });

    test('Home Vision editor shows the same rows with the current plan marked', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      const tabs = page.locator('.p-tabbar');
      await tabs.getByRole('button',{name:'Week'}).click();
      for (let i=0;i<6;i++) await page.locator('.demo-step',{hasText:'+1 day'}).click();
      for (let i=0;i<10;i++) await page.locator('.demo-step',{hasText:'+1 hour'}).click();
      await tabs.getByRole('button',{name:'Home'}).click();
      await page.locator('[data-open-editor=vision]').click();
      await expect(page.locator('#p-close-editor')).toHaveAttribute('aria-expanded','true');
      const rows = page.locator('.plan-row');
      await expect(rows.first()).toBeVisible();
      await expect(page.locator('[data-editor-body=vision] > [data-explainer=how-vision]:last-child')).toHaveCount(1);
      for(const row of await rows.all())await expect(row).toBeEnabled();
      await expect(rows).toHaveCount(4);
      await expect(page.locator('.plan-row.is-selected')).toHaveCount(1);
      expect(await page.locator('.plan-row-label').allInnerTexts()).toEqual(ROWS);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: `${SHOTS}vision-rows-home-${width}.png`, fullPage: true});
    });
  });
}
