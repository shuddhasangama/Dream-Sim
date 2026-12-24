import {test,expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

for (const width of [320,390]) test('Guru exchanges require review and clear on collapse at '+width,async({page},info)=>{
  await page.setViewportSize({width,height:844});
  await page.route('**/src/preview.js',async route=>{
    const response=await route.fetch();
    const source=(await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response,body:source+`
      export function previewTransport(){
        const base=baseTransport();
        const choices=Object.fromEntries(['invitation','instagram','linkedin','facebook','phone','whatsapp','snapchat'].map(channel=>
          [channel,{mine:false,other:channel==='instagram',shared:false,revision:'new'}]));
        choices.phone.own='•••• 1234';
        window.exchangeCalls=[];
        return async(path,method,body,...args)=>{
          if(path==='/api/v1/lock-ins/example/sharing'){
            if(method==='POST'){
              window.exchangeCalls.push(body);
              const c=choices[body.channel];
              c.revision=String(window.exchangeCalls.length);
              if(body.contact_value)c.own=body.contact_value;
              if(body.action==='accept')Object.assign(c,{shared:true,mine:true,contact:'@partner'});
              if(body.action==='withdraw')Object.assign(c,{shared:false,mine:false,other:false,contact:null});
            }
            return {status:200,data:{data:{available:true,signed:true,activities:['Coffee'],days:['2027-07-03'],choices:structuredClone(choices)},error:null}};
          }
          const r=await base(path,method,body,...args);
          if(path==='/api/v1/guidance'){
            if(${width}===320)r.data.data.date_context={sharing_pair_id:'example',shared_activities:['Travel']};
            else Object.assign(r.data.data,{date_context:null,sharing_pair_id:'example',topic_stage:'relationship'});
          }
          return r;
        };
      }`});
  });
  await page.goto('/');
  await signInMember(page);
  await page.locator('.p-tabbar').getByRole('button',{name:'Guru'}).click();
  const title=page.locator('.guide-sharing>summary');
  await expect(title).toBeVisible();
  await expect(title).toContainText('1 to review');
  await expect(page.locator('.guide-panel[open]')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('closed.png')});
  await title.click();
  const select=key=>page.locator('button.exchange-switch[data-choice='+key+']').click();
  await expect(page.locator('.exchange-row')).toHaveCount(7);
  await page.screenshot({path:info.outputPath('choices.png'),fullPage:true});
  await select('instagram');
  await page.getByRole('textbox').fill('@mine');
  await page.screenshot({path:info.outputPath('entry.png')});
  await page.getByText('Save privately',{exact:true}).click();
  await expect(page.locator('.exchange-row').nth(1)).toContainText('@mine');
  await expect(page.locator('.guide-sharing')).not.toContainText('@partner');
  await select('instagram');
  await page.getByText('Agree and share').click();
  await expect(title).not.toContainText('to review');
  await expect(page.locator('.guide-sharing')).toContainText('@partner');
  await select('instagram');
  await page.getByRole('button',{name:'Stop sharing'}).click();
  await expect(page.locator('.guide-sharing')).not.toContainText('@partner');
  await select('invitation');
  await page.getByText('Send invitation').click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await page.evaluate(()=>window.exchangeCalls.map(c=>c.action))).toEqual(['save','accept','withdraw','request']);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await title.click();
  await expect(page.locator('.exchange-row')).toHaveCount(0);
});
