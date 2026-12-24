import {test,expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test('shared-clock polling refreshes read screens, hides manual jumps, and preserves edited forms',async({page})=>{
  // Substitute only the local preview transport; no backend or real clock changes.
  await page.route('**/src/preview.js',async route=>{
    const response=await route.fetch();
    const source=(await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response,body:source+`
      export function previewTransport() {
        const base=baseTransport();
        return async (...args)=>{
          const result=await base(...args);
          if (args[0].endsWith('/journey/status') || args[0].endsWith('/week')) {
            result.data.data.clock={mode:'simulation',week:1,day:'Mon',hour:window.__testHour || 12};
            result.data.data.accelerated_test={enabled:true,step:1,finished:false};
          }
          return result;
        };
      }`});
  });
  await page.clock.install();
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('.accelerated-banner')).toContainText('Mon 12:00');
  await page.locator('.p-tabbar').getByRole('button',{name:'Week',exact:true}).click();
  await expect(page.locator('[data-advance]')).toHaveCount(0);
  await page.evaluate(()=>{window.__testHour=13;});
  await page.clock.fastForward(15000);
  await expect(page.locator('.p-now-pill')).toContainText('MON 1:00 PM IST');
  await page.locator('.p-tabbar').getByRole('button',{name:'Home',exact:true}).click();
  await page.locator('[data-ring="stats"]').click();
  await page.locator('[data-open-editor]').click();
  await page.locator('#dashboard-stats-form-lifestyle:not([open]) > summary').click();
  await page.locator('input[name=weight_kg]').fill('69');
  await page.evaluate(()=>{window.__testHour=14;});
  await page.clock.fastForward(15000);
  await expect(page.locator('.accelerated-banner')).toContainText('unsaved screen is preserved');
  await expect(page.locator('input[name=weight_kg]')).toHaveValue('69');
  // ui-ux 8: the shared confirm sheet replaces window.confirm.
  await page.getByRole('button',{name:'Refresh current step'}).click();
  await page.getByRole('alertdialog').getByRole('button',{name:'Refresh'}).click();
  await expect(page.locator('.accelerated-banner')).toContainText('Mon 14:00');
});
