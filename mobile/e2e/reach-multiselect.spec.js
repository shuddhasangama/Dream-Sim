import {test,expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';
const PATCH=`
export function previewTransport(){
 const base=baseTransport();
 const choices=['religion','nationality','education','diet','smoking','drinking'].map((field,i)=>({field,name:({diet:'veg_only',smoking:'non_smoker',drinking:'non_drinker'})[field]||field,label:field[0].toUpperCase()+field.slice(1),options:[['Hindu','Jain','Christian'],['IN','US'],['Graduate','Masters'],['Vegan','Everything'],['Never','Occasionally'],['Never','Socially']][i],selected:[],ignored:true}));
 const places=[{id:'hsr-layout',name:'HSR Layout',zone:'South East'},{id:'malleshwaram',name:'Malleshwaram',zone:'West',landmark:'Orion Mall'},...Array.from({length:19},(_,i)=>({id:'test-'+i,name:'Place '+i,zone:'East'}))];
 choices.push({field:'neighbourhoods',name:'neighbourhoods',label:'Neighbourhoods',places,options:places.map(p=>p.id),selected:[],ignored:true});
 let prefs={city:'Bangalore',cities:['Bangalore','Mumbai'],values:{neighbourhoods:['blr'],diet:'Vegan',cuisine:['Thai'],budget:['Budget']},options:{neighbourhoods:[{id:'blr',name:'Indiranagar'}],diet:['Vegan'],cuisine:['Thai'],budget:['Budget']},neighbourhoods_by_city:{Bangalore:[{id:'blr',name:'Indiranagar'}],Mumbai:[{id:'bom',name:'Bandra'}]},diet_locked:true,missing:[],location_locked:false};
 return async(path,...rest)=>{
  if(path.endsWith('/profile/date-preferences')){
   if(rest[0]==='PUT'){window.__savedLocation=rest[1];prefs={...prefs,values:rest[1],city:rest[1].city};}
   return {status:200,data:{data:prefs,error:null}};
  }
  if(path.endsWith('/reach/set-choices')){
   const b=rest[1];window.__savedChoice=b;const f=choices.find(f=>f.field===b.field);f.selected=b.selected_values;f.ignored=!f.selected.length;
   const result=await base('/api/v1/reach','GET');result.data.data.partner_choices=choices;return result;
  }
  const result=await base(path,...rest);
  if(path.endsWith('/reach')&&result.data?.data){result.data.data.partner_choices=choices;result.data.data.zero_reason={message:'Old explanation',fixes:[]};}
  return result;
 };
}`;
test('REACH multiselect persists and city switch clears neighbourhoods',async({page},info)=>{
 await page.setViewportSize({width:320,height:844});
 await page.route('**/src/preview.js',async route=>{const response=await route.fetch();await route.fulfill({response,body:(await response.text()).replace('export function previewTransport()','function baseTransport()')+PATCH});});
 await page.goto('/');await signInMember(page);
 await page.locator('.p-tabbar').getByRole('button',{name:'Reach',exact:true}).click();
 await expect(page.getByText('REACH — Reality Check',{exact:true})).toBeVisible();
 await expect(page.getByText('Who you want vs Who wants you back.',{exact:true})).toBeVisible();
 await page.getByText('Review your filters',{exact:true}).click();
 await expect(page.locator('.zero-reason')).toHaveCount(0);
 await page.getByRole('button',{name:'Adjust Religion',exact:true}).click();
 await page.getByLabel('Hindu',{exact:true}).check();await page.getByLabel('Jain',{exact:true}).check();
 await page.locator('#reach-choice-form').getByRole('button',{name:'Apply'}).click();
 await expect(page.locator('[data-chip="religion"]')).toContainText('Hindu, Jain');
 await page.getByRole('button',{name:'Adjust Religion',exact:true}).click();
 await expect(page.getByLabel('Jain',{exact:true})).toBeChecked();
 await page.getByRole('button',{name:'Cancel',exact:true}).click();
 await page.getByRole('button',{name:'Edit city & neighbourhoods',exact:true}).click();
 await page.locator('#date-prefs-city').selectOption('Mumbai');
 await expect(page.getByLabel('Bandra',{exact:true})).not.toBeChecked();
 await expect(page.getByText('Indiranagar',{exact:true})).toHaveCount(0);
 await page.getByLabel('Bandra',{exact:true}).check();
 await page.getByRole('button',{name:'Save date preferences'}).click();
 await expect.poll(()=>page.evaluate(()=>window.__savedLocation)).toMatchObject({city:'Mumbai',neighbourhoods:['bom']});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:info.outputPath('reach-multiselect.png'),fullPage:true});
});

test('area filter searches landmarks and clears back to Any',async({page})=>{
 await page.setViewportSize({width:320,height:740});
 await page.route('**/src/preview.js',async route=>{const response=await route.fetch();await route.fulfill({response,body:(await response.text()).replace('export function previewTransport()','function baseTransport()')+PATCH});});
 await page.goto('/');await signInMember(page);
 await page.locator('.p-tabbar').getByRole('button',{name:'Reach',exact:true}).click();
 await page.getByText('Review your filters',{exact:true}).click();
 const chip=page.locator('[data-chip="neighbourhoods"]');
 await expect(chip).toContainText('Any');
 await chip.locator('.chip-tap').click();
 const form=page.locator('#reach-choice-form');
 await form.getByRole('searchbox').fill('orion');
 await expect(form.locator('.chip-option:visible')).toHaveCount(1);
 await form.getByText('Malleshwaram',{exact:true}).click();
 await form.getByText('Apply').click();
 await expect(chip).toContainText('Malleshwaram');
 await chip.locator('.chip-more').click();
 await form.getByText('Any neighbourhood').click();
 await form.getByText('Apply').click();
 await expect(chip).toContainText('Any');
 expect(await page.evaluate(()=>window.__savedChoice.selected_values)).toEqual([]);
});
