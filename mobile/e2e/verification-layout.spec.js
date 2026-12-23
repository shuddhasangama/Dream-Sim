// verify-screen-reorg: at 375 px the Verification screen shows at most 5 top-level cards in each state,
// and the header and "Your steps" are one group. Screenshots go to ../outputs/verify-reorg/ (not tracked).
import {test, expect} from '@playwright/test';
import {states} from '../tests/fixtures/verifyStates.js';

test.use({viewport: {width: 375, height: 800}});

for (const [name, data] of Object.entries(states)) {
  test(`375 px: ${name} shows at most 5 top-level cards`, async ({page}) => {
    await page.goto('/'); await page.getByLabel('Phone number').waitFor();
    await page.evaluate(async (data) => {
      const {render} = await import('/src/screens/verification.js');
      const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
      document.querySelector('#app').innerHTML = render({data, safe});
    }, data);
    const cards = page.locator('.verify-flow > .card, .verify-flow > .verify-group');
    const n = await cards.count();
    let visible = 0;
    for (let i = 0; i < n; i++) if (await cards.nth(i).isVisible()) visible++;
    expect(visible, `${name}: ${visible} visible cards`).toBeLessThanOrEqual(5);
    await expect(page.locator('[data-explainer="how-verify"]')).toBeVisible();
    await expect(page.locator('#verification-steps')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);   // no sideways scroll
    await page.waitForTimeout(400);                                                                      // the header's fade-in has finished
    await page.screenshot({path: `../outputs/verify-reorg/${name}-375.png`, fullPage: true});
  });
}

test('OTP help opens and closes without accepting consent or starting a session', async ({page}) => {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async payment => {
    const {render,bind}=await import('/src/screens/verification.js');
    const data={enabled:true, payment, digilocker:{enabled:true, consent_version:'digilocker-screening-v4', consent_text:'Test consent'}};
    const root=document.querySelector('#app');
    root.innerHTML=render({data,safe:String});
    bind(root,{data,session:{},run:fn=>fn()});
  }, states.midFlow.payment);
  await page.locator('#digilocker-help').click();
  await expect(page.getByRole('alertdialog')).toContainText('old number');
  await page.getByRole('button',{name:'Close',exact:true}).click();
  await expect(page.locator('#digilocker-start input[name=consent]')).not.toBeChecked();
  await expect(page.locator('#digilocker-start')).toContainText('profile gender');
});

test('Signup greeting is optional, saves and clears without changing required Basics', async ({page}) => {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async () => {
    const {render,bind}=await import('/src/signupStats.js');
    const data={values:{age:31,gender:'female',city:'Bangalore'},options:{gender:['female'],cities:[{name:'Bangalore'}],
      fields:{},ranges:{},health:[],boundary_options:['handshake','hug']}};
    const root=document.querySelector('#app');
    root.innerHTML=render({data,safe:String});
    window.saved=[];
    bind(root,{data,run:fn=>fn(),patch:()=>{},session:{
      put:async (url,body)=>{window.saved.push([url,body.boundary]);return data;},
      get:async ()=>({next_step:2})
    }});
  });
  await page.locator('#signup-date-preferences > summary').click();
  const greeting=page.locator('select[name=boundary]');
  await expect(greeting).toHaveValue('');
  await expect(greeting).toHaveJSProperty('required',false);
  for(const value of ['', 'handshake', '']){
    await greeting.selectOption(value);
    await page.locator('#signup-stats-modern').evaluate(el=>el.requestSubmit());
  }
  expect(await page.evaluate(()=>window.saved)).toEqual(['','handshake',''].map(v=>['/api/v1/signup/stats',v]));
});
