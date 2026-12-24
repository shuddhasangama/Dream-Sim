import {test, expect} from '@playwright/test';

test('Guru uses only known shared interests and an eligible date opens the existing debrief', async ({page})=>{
  await page.goto('/');
  await page.evaluate(async () => {
    const screen = await import('/src/screens/guruGuide.js');
    const root = document.createElement('main');
    document.body.replaceChildren(root);
    const ctx = {safe:String, data:{date_context:{
        phase:'next_step_agreement', shared_activities:['Unknown words','Cooking','Music'],
        shared_feedback:{green_flags:['On time'],red_flags:[]},
      }}, journey:{surfaces:[{key:'debrief',eligible:true,request:{method:'GET'}}]}};
    root.innerHTML = screen.render(ctx);
    screen.bind(root, ctx);
  });
  await expect(page.locator('.guide-starter')).toContainText('Cooking');
  await expect(page.locator('.guide-debrief')).toContainText('On time');
  await expect(page.locator('[data-nav="debrief"]')).toHaveText('Review next steps');
  await page.locator('.guide-faq>summary').click();
  await expect(page.locator('.guide-faq details[open] p')).toContainText('does not accept');
  await page.locator('.guide-starter>summary').click();
  await page.getByRole('button',{name:'Another question'}).click();
  await expect(page.locator('.guide-starter')).toContainText('Music');
  await expect(page.locator('.guru-guide')).not.toContainText('Unknown words');
});

test('Pass, continue and relationship decisions accept no written reason', async ({page})=>{
  await page.goto('/');
  await page.evaluate(async()=>{
    const screen = await import('/src/screens/debrief.js');
    const root = document.createElement('main');
    document.body.replaceChildren(root);
    const ctx = {safe:String, data:{plan_id:'one',feedback_open:true,
        my_feedback:{green_flags:['On time','Actually listened'],red_flags:[]},
        decision_options:['continue','pass','relationship']},
      run:fn=>fn(), patch:()=>{}, refreshJourney:async()=>{},
      session:{post:async (path,body)=>{window.decision={path,body};}}};
    root.innerHTML = screen.render(ctx);
    screen.bind(root,ctx);
  });
  await expect(page.getByRole('textbox')).toHaveCount(0);
  await page.getByRole('button',{name:'Pass',exact:true}).click();
  expect(await page.evaluate(()=>window.decision)).toBeUndefined();
  await page.getByRole('alertdialog').getByRole('button',{name:'Pass',exact:true}).click();
  expect(await page.evaluate(()=>window.decision)).toEqual({path:'/api/v1/date-plans/one/feedback/decision',body:{decision:'pass'}});
});
