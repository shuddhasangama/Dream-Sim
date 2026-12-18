import {test,expect} from '@playwright/test';
async function setup(page){
 await page.goto('/');
 await page.evaluate(async()=>{
  const safety=await import('/src/memberSafety.js');
  const debrief=await import('/src/screens/debrief.js');
  document.body.innerHTML='<main id="safety-test"></main>';
  window.calls=[];window.failSafety=false;
  const ctx={safe:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),data:{plan_id:'date-test',feedback_open:true,my_feedback:{green_flags:[],red_flags:[]},green_flag_options:['Respectful','Listened'],red_flag_options:['Pressure']},session:{post:async(path,body)=>{window.calls.push({path,body});if(window.failSafety)throw new Error('Offline. Please retry.');return {received:true,blocked:body.action!=='report'};}},refreshJourney:async()=>{},navigateTo:key=>{window.destination=key;}};
  const root=document.querySelector('main');root.innerHTML=debrief.render(ctx)+safety.safetyForScreen('debrief',ctx);safety.bindSafety(root,ctx);
 });
}
test('report submits independently of mandatory green flags',async({page})=>{
 await setup(page);
 await expect(page.locator('.member-safety')).not.toHaveAttribute('open','');
 await page.locator('.member-safety > summary').click();
 await expect(page.getByRole('button',{name:'Share flags and continue',exact:true})).toBeDisabled();
 await page.getByRole('button',{name:'Report user',exact:false}).first().click();
 await page.getByLabel('What happened?').selectOption('consent');
 await page.getByRole('button',{name:'Submit report',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Report received'})).toBeVisible();
 expect(await page.evaluate(()=>window.calls[0].body.action)).toBe('report');
});
test('failed send preserves text and retry identifier; block is explicit',async({page})=>{
 await setup(page);
 await expect(page.locator('.member-safety')).not.toHaveAttribute('open','');
 await page.locator('.member-safety > summary').click();await page.evaluate(()=>window.failSafety=true);
 await page.getByRole('button',{name:'Report & block user'}).click();
 await page.getByLabel('What happened?').selectOption('unsafe');
 await page.getByLabel('Anything else?').fill('Unsafe behaviour at the venue');
 await page.getByRole('button',{name:'Submit report & block'}).click();
 await expect(page.getByRole('alert')).toContainText('Offline');
 await expect(page.getByLabel('Anything else?')).toHaveValue('Unsafe behaviour at the venue');
 await page.evaluate(()=>window.failSafety=false);
 await page.getByRole('button',{name:'Submit report & block'}).click();
 await expect(page.getByText('This person is now blocked.',{exact:false})).toBeVisible();
 const calls=await page.evaluate(()=>window.calls);expect(calls[0].body.request_id).toBe(calls[1].body.request_id);
 await page.getByRole('button',{name:'Done',exact:true}).click();expect(await page.evaluate(()=>window.destination)).toBe('week');
});
test('cancel sends nothing and mobile layout fits',async({page})=>{
 await setup(page);
 await expect(page.locator('.member-safety')).not.toHaveAttribute('open','');
 await page.locator('.member-safety > summary').click();await page.getByRole('button',{name:'Block without reporting'}).click();
 await page.getByRole('button',{name:'Cancel',exact:true}).click();
 expect(await page.evaluate(()=>window.calls.length)).toBe(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
 await page.screenshot({path:'../outputs/member-safety-debrief.png',fullPage:true});
});
