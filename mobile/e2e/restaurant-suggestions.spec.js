import {test, expect} from '@playwright/test';

test.use({viewport: {width: 360, height: 800}});
test('reopening a restaurant list resolves three names once and shows the partner pick', async ({page})=>{
  await page.goto('/');
  await page.evaluate(async ()=>{
    const screen=await import('/src/screens/plan.js');
    const root=document.createElement('div');
    root.id='restaurant-reopen';
    document.body.prepend(root);
    window.lookups=[];
    const options=['a','b','c'].map(place_id=>({place_id,can_load:true}));
    const restaurant={mode:'suggest',state:'waiting',partner_choice:'b',options,revision:3};
    const ctx={data:{id:'plan',restaurant},safe:v=>String(v??''),run:fn=>fn(),
      session:{post:async (path,body)=>{
        if (!path.endsWith('/details')) throw Error(path);
        window.lookups.push(body.place_id);
        return {...restaurant,options:options.map(o=>o.place_id===body.place_id?{...o,name:'Cafe '+o.place_id}:o)};
      }},
      patch:data=>{ctx.data=data;root.innerHTML=screen.render(ctx);screen.bind(root,ctx);}
    };
    ctx.patch(ctx.data);
  });
  const root=page.locator('#restaurant-reopen');
  await expect(root.locator('.place-option h3')).toHaveText(['Cafe a','Cafe b','Cafe c']);
  await expect(root.locator('.place-option').nth(1)).toContainText('Accept and confirm');
  expect(await page.evaluate(()=>window.lookups)).toEqual(['a','b','c']);
});

test('self-booking on a date plan keeps choices, Maps and booking separate from payments', async ({page}) => {
  await page.goto('/');
  await page.evaluate(async () => {
    const {render, bind} = await import('/src/screens/plan.js');
    const root = document.createElement('div');
    root.id = 'date-test';
    document.body.prepend(root);
    const opt = {number:1, place_id:'demo', maps_url:'https://www.google.com/maps/search/?api=1&query=restaurant&query_place_id=demo'};
    const start = {mode:'suggest', state:'ready', revision:0, can_search:true, options:[], tier:'enterprise'};
    const list = {...start, revision:1, state:'options', can_search:false, options:[{...opt, name:'Garden Kitchen', rating:4.5, reviews:65, approximate:true}]};
    const chosen = {...list, revision:2, state:'chosen', selected:opt, options:[]};
    window.testCalls = [];
    const ctx = {
      safe: v => String(v ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
      data:{id:'plan:1', status:'confirmed', restaurant:start, booking:{}, venue:'Restaurant booking pending'},
      session:{
        post:async (path, body) => {
          window.testCalls.push({path, body});
          if (path.endsWith('/search')) return list;
          if (path.endsWith('/choose')) return {...list, state:'waiting', my_choice:body.place_id, options:[opt]};
          if (path.endsWith('/booked')) return {...chosen, state:'booked', note:body.note};
          throw Error(path);
        },
        get:async () => chosen
      },
      payments:{browser:{open:async ({url}) => {window.testMap = url;}}},
      run(fn) {this.patch(this.data); return fn();},
      patch(data) {ctx.data = data; root.innerHTML = render(ctx); bind(root,ctx);}
    };
    ctx.patch(ctx.data);
  });
  const root = page.locator('#date-test');
  await expect(root).not.toContainText('Book directly.');
  await expect(root).not.toContainText(/Simulation|deposit|Restaurant booking pending|Directions/);
  await root.getByText('Find restaurants').click();
  await expect(root).toContainText('Book directly.');
  await expect(root).toContainText('Garden Kitchen');
  await expect(root).toContainText('Price approx.');
  await root.getByRole('button', {name:'Google Maps'}).click();
  expect(await page.evaluate(() => window.testMap)).toContain('query_place_id=demo');
  await root.getByRole('button',{name:'Choose', exact:true}).click();
  await expect(root).toContainText('Waiting for your match');
  await expect(root.getByText('Mark as booked')).toHaveCount(0);
  await expect(root.getByText('Refresh status')).toHaveCount(0);
  await expect(root).toContainText('You both chose', {timeout:15000});
  await expect(root).toContainText('Contact the restaurant to book.');
  await expect(root).toContainText('Garden Kitchen');
  await root.locator('#booking-note').fill('Table for two <test>');
  await root.getByText('Mark as booked', {exact:true}).click();
  await expect(root).toContainText('Marked as booked');
  await expect(root).toContainText('Table for two <test>');
  expect(await page.evaluate(() => window.testCalls)).toEqual([
    {path:'/api/v1/date-plans/plan%3A1/restaurant/suggestions/search',body:{revision:0}},
    {path:'/api/v1/date-plans/plan%3A1/restaurant/suggestions/choose',body:{revision:1,place_id:'demo'}},
    {path:'/api/v1/date-plans/plan%3A1/restaurant/suggestions/booked',body:{revision:2,note:'Table for two <test>'}}
  ]);
});
