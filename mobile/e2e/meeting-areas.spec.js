import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const places=JSON.parse(readFileSync(new URL('../../launch_neighbourhoods.json',import.meta.url),'utf8')).Bangalore;
test.beforeEach(async({page})=>{
  await page.route('**/area-preview',route=>route.fulfill({contentType:'text/html',body:'<main></main>'}));
  await page.goto('/area-preview');
});

test('signup can find landmarks and select five of the 21 areas',async({page})=>{
  await page.evaluate(async places=>{
    const {neighbourhoodFields}=await import('/src/signupStats.js');
    const {bindFilters,bindLimits}=await import('/src/ui/limitChoice.js');
    const root=document.querySelector('main');
    root.innerHTML=neighbourhoodFields('Bangalore',[],{neighbourhoods_by_city:{Bangalore:places}},String);
    bindFilters(root);bindLimits(root);
  },places);
  await page.locator('summary').click();
  const search=page.getByRole('searchbox');
  await expect(page.locator('.chip-option')).toHaveCount(21);
  for(const term of ['Orion Mall','Bellandur','Whitefield','Jayanagar','Indiranagar']){
    await search.fill(term);
    await page.locator('.chip-option:visible').filter({hasText:term}).first().click();
  }
  await expect(page.locator('input:checked')).toHaveCount(5);
  await expect(page.locator('input[value="malleshwaram-rajajinagar"]')).toBeChecked();
});

test('Week requires an explicit meeting area and sends it with confirmation',async({page})=>{
  await page.evaluate(async places=>{
    const week=await import('/src/screens/week.js');
    const root=document.querySelector('main');
    const proposal={id:'p',profile:{age:29,city:'Bangalore',verification:'Verified'},
      expires_at:'2027-01-01T10:00:00Z',meeting_area:{options:places.filter(p=>p.booking)}};
    const ctx={safe:String,data:{mode:'discovery',quota:3,message:'',proposals:[proposal],profiles:[]},
      run:fn=>fn(),patch:()=>{},refreshJourney:async()=>{},
      session:{get:async()=>({}),post:async(path,body)=>{window.saved={path,body};}}};
    root.innerHTML=week.render(ctx);week.bind(root,ctx);
  },places);
  const button=page.getByRole('button',{name:'Agree to this area'});
  await button.click();
  expect(await page.evaluate(()=>window.saved)).toBeUndefined();
  await expect(page.locator('select option')).toHaveCount(11);
  await page.locator('select').selectOption('bellandur');
  await button.click();
  expect(await page.evaluate(()=>window.saved)).toEqual({path:'/api/v1/discovery/confirm',body:{proposal_id:'p',meeting_area:'bellandur'}});
});
