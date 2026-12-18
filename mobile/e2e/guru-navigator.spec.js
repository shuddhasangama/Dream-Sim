import {test,expect} from '@playwright/test';
async function mount(page,module,data){
 await page.goto('/');
 await page.evaluate(async({module,data})=>{
  const screen=await import(`/src/screens/${module}.js`);
  const root=document.createElement('main');root.className='container';document.body.replaceChildren(root);window.sent=[];
  const ctx={data,safe:v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),journey:{user:{user_id:'owner'}},session:{post:async(path,body)=>{window.sent.push({path,body});return data.navigator;},put:async(path,body)=>{window.sent.push({path,body});return data;}},run:async fn=>{await fn();},patch:()=>{},refreshJourney:async()=>{}};
  root.innerHTML=screen.render(ctx);screen.bind(root,ctx);
 },{module,data});
}
test('Debrief only uses listed flags and permits three greens but only two reds',async({page})=>{
 await mount(page,'debrief',{plan_id:'plan-one',feedback_open:true,my_feedback:{green_flags:[],red_flags:[]},green_flag_options:['Listened','Kind','On time'],red_flag_options:['Late','Rude','Distracted']});
 await page.getByRole('button',{name:'Listened',exact:true}).click();
 await expect(page.getByRole('button',{name:'Share flags and continue'})).toBeDisabled();
 await expect(page.getByRole('textbox')).toHaveCount(0);
 await page.getByRole('button',{name:'On time',exact:true}).click();
 await page.getByRole('button',{name:'Kind',exact:true}).click();
 for(const name of ['Late','Rude','Distracted'])await page.getByRole('button',{name,exact:true}).click();
 await page.getByRole('button',{name:'Share flags and continue'}).click();
 const call=await page.evaluate(()=>window.sent[0]);
 expect(call.body.green_flags).toEqual(['Listened','On time','Kind']);expect(call.body.red_flags).toEqual(['Late','Rude']);
 expect(call.body.share_feedback).toBe(true);
});
test('Old history and AI offers are ignored even if returned by a stale backend',async({page})=>{
 await mount(page,'guruGuide',{topic_stage:'planning',navigator:{enabled:true,history:[{text:'private words'}],subscription:{locked:true}}});
 await expect(page.locator('.guru-guide')).not.toContainText(/private words|Subscribe|Renew|Coach/);
 await expect(page.getByRole('textbox')).toHaveCount(0);
 await page.locator('.guide-starter>summary').click();
 await expect(page.getByRole('button',{name:'Another question'})).toBeVisible();
 expect(await page.evaluate(()=>window.sent)).toEqual([]);
});
