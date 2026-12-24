import {test,expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

for(const width of [320,390]) test('matched Home keeps Twogether and full Stats read-only at '+width,async({page},testInfo)=>{
 await page.setViewportSize({width,height:844});
 await page.route('**/src/preview.js',async route=>{
  const response=await route.fetch();
  const source=(await response.text()).replace('export function previewTransport()', 'function baseTransport()');
  await route.fulfill({response,body:source+`
   export function previewTransport(){
    const base=baseTransport();
    return async(path,method,...args)=>{
     const r=await base(path,method,...args);
     const d=r?.data?.data;
     if(method==='GET'&&d){
      if(path==='/api/v1/journey/status'){
       d.user.journey_state='dating';
       d.current_lock_in={id:'example',status:'active'};
      }
      if(path==='/api/v1/profile/vision'){
       d.template_key='two';
       d.goals=[{key:'Intimacy',stance:['Emotional','Physical']},{key:'Cohabitate'},{key:'Travel together'}];
      }
      if(path==='/api/v1/profile/stats'){
       d.details={city:'Bengaluru',gender:'Female',employment_category:'Self-employed',neighbourhoods:['Indiranagar','Ulsoor']};
       for (const row of d.rows) if(row.key in d.details) row.value=d.details[row.key];
      }
     }
     return r;
    };
   }`});
 });
 await page.goto('/');
 await signInMember(page);
 await page.locator('[data-ring="vision"]').click();
 await page.locator('[data-open-editor="vision"]').click();
 const panel=page.locator('[data-editor-body=vision]');
 await expect(panel.getByText('Twogether plan',{exact:true})).toBeVisible();
 await expect(panel.locator('.plan-row')).toHaveCount(4);
 await expect(panel.locator('.plan-row.is-selected')).toContainText('2together');
 await expect(panel.locator('.signup-pillar-tile')).toHaveCount(4);
 await expect(panel.getByText('Closeness that matters')).toBeVisible();
 await expect(panel.locator('[value=Emotional]')).toBeChecked();
 await expect(panel.locator('[value=Physical]')).toBeChecked();
 await expect(panel.locator('form, input:enabled, button:enabled:not(.explainer-head)')).toHaveCount(0);
 await expect(panel.locator('[data-signup-pillar="Kids"]')).not.toBeChecked();
 await expect(panel.locator('[data-signup-pillar="Cohabitate"]')).toBeChecked();
 await expect(panel.locator('[data-signup-pillar="Travel together"]')).toBeChecked();
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
 await panel.locator('.signup-vision').screenshot({path:testInfo.outputPath('vision.png'),animations:'disabled',style:'.brandbar,.p-tabbar {visibility:hidden!important}'});
 await page.locator('#p-close-editor').click();
 await page.locator('[data-ring=stats]').click();
 await page.locator('[data-open-editor=stats]').click();
 const stats=page.locator('.saved-stats');
 await stats.locator('summary',{hasText:'Basics'}).click();
 await expect(stats.getByText('Bengaluru')).toBeVisible();
 await expect(stats.locator('form')).toHaveCount(1);
 await expect(stats.locator('#profile-boundary')).toHaveCount(1);
 await expect(stats.locator(':is(input,button,select,textarea):not(#profile-boundary *)')).toHaveCount(0);
 for(const label of ['Work & education','Date preferences']){
  await stats.locator('summary',{hasText:label}).click();
  await expect(stats.getByText(label==='Date preferences'?'Indiranagar, Ulsoor':'Self-employed')).toBeVisible();
 }
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
 await stats.screenshot({path:testInfo.outputPath('stats.png'),animations:'disabled',style:'.brandbar,.p-tabbar {visibility:hidden!important}'});
});
