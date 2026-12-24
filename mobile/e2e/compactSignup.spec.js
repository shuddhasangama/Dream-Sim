import {test, expect} from '@playwright/test';

test.use({viewport:{width:360,height:800}});
test('compact signup saves independent budget and cuisine choices, and reopens them', async ({page}, testInfo) => {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async () => {
    const stats = await import('/src/signupStats.js');
    const root = document.querySelector('#app');
    const safe = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
    const data = {values:{age:29,gender:'female',city:'Bangalore',employment_category:'Freelancer'},
      options:{gender:['female','male'],cities:[{name:'Bangalore'}],neighbourhoods_by_city:{
        Bangalore:['HSR Layout','Indiranagar','Koramangala','Whitefield'].map(name=>({id:name,label:name,name}))},
        fields:{employment_category:['Self-employed','Salaried'],education:['Masters','Bachelors'],
          smoking:['Never','Sometimes'], drinking:['Never','Socially'],fitness_routine:['Gym','Walk'],
          cuisine:['Indian','Thai','Italian','Japanese','Continental','Korean','Chinese','Mexican','Any'],
          budget:['Under 800','800 – 2,000','Any'],diet:['Vegan','Vegetarian','Everything','Jain','Halal','Eggetarian']},
        ranges:{height_cm:[140,210],weight_kg:[40,150],waist_in:[20,70]}}};
    function render(d) {
      root.innerHTML=stats.render({data:d,safe});
      stats.bind(root,{data:d,safe,patch:render,run:fn=>fn(),session:{
        put:async (_,body)=>{window.savedStats=body;return {...d,values:{...d.values,...body.fields}};},
        get:async ()=>({next_step:2})
      }});
    }
    render(data);
  });
  const form = page.locator('#signup-stats-modern');
  const section = id=>form.locator('#signup-'+id+' > summary');
  const box = (key,v)=>form.locator('input[name="s__'+key+'"][value="'+v+'"]');
  const picker = key=>form.locator('details.choice-dropdown').filter({has:page.locator('[name="s__'+key+'"]')}).locator('summary');
  await expect(form.locator('[name=s__food_needs],[name=s__venue_accessibility],[name=s__height_ft],[name=s__height_in]')).toHaveCount(0);
  for(const k of ['smoking','drinking','fitness_routine','employment_category','education'])
    await expect(form.locator('select[name=s__'+k+']')).toHaveCount(1);
  await expect(form.locator('select[name=s__employment_category]')).toHaveValue('Self-employed');
  await section('date-preferences').click();
  await expect(form.locator('#signup-date-preferences .form-section-helper')).toHaveCount(0);
  expect(await picker('budget').evaluate(el=>getComputedStyle(el,'::after').content)).toBe('none');
  await picker('neighbourhoods').click();
  for(const v of ['Indiranagar','Whitefield','Koramangala']) await box('neighbourhoods',v).check();
  await box('neighbourhoods','HSR Layout').click();
  await expect(box('neighbourhoods','HSR Layout')).toBeChecked();
  await picker('budget').click();
  await box('budget','Any').check();
  await box('budget','Under 800').check();
  await box('budget','800 – 2,000').check();
  await expect(box('budget','Any')).not.toBeChecked();
  await picker('cuisine').click();
  await form.locator('#q-s__cuisine [data-chip-filter]').fill('Thai');
  await expect(box('cuisine','Any')).toBeVisible();
  await form.locator('#q-s__cuisine [data-chip-filter]').clear();
  await box('cuisine','Thai').check();
  await box('cuisine','Italian').check();
  await box('cuisine','Any').check();
  await expect(form.locator('[name=s__cuisine]:checked')).toHaveCount(1);
  await picker('cuisine').click();
  await expect(picker('cuisine')).toContainText('Any');
  await expect(picker('budget')).toContainText('Under 800, 800 – 2,000');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await form.locator('#signup-date-preferences').screenshot({path:testInfo.outputPath('date.png')});
  await section('lifestyle').click();
  await form.locator('input[name=s__height_cm]').fill('172');
  await form.locator('select[name=s__smoking]').selectOption('Never');
  await form.locator('button[type=submit]').click();
  await expect(form.locator('.is-saved')).toBeVisible();
  const fields = await page.evaluate(()=>window.savedStats.fields);
  expect(fields).toMatchObject({neighbourhoods:['HSR Layout','Indiranagar','Koramangala','Whitefield'],budget:['Under 800','800 – 2,000'],cuisine:['Any'],height_cm:172,smoking:'Never'});
  expect(fields).not.toHaveProperty('food_needs');
  expect(fields).not.toHaveProperty('venue_accessibility');
  await section('date-preferences').click();
  await expect(picker('budget')).toContainText('Under 800, 800 – 2,000');
  await expect(picker('cuisine')).toContainText('Any');
});
