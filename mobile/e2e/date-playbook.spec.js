import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

test.use({viewport:{width:360,height:800}});
const id = 'ChIJ_Demo-MG_Road_Bengaluru';
async function show(page, signed=false) {
  await page.goto('/');
  await page.evaluate(async ({id,signed}) => {
    const screen = await import('/src/screens/ceremony.js');
    const {hydrateIcons} = await import('/src/icons.js');
    const root = document.createElement('main');
    root.className = 'container';
    root.id = 'date-copy';
    document.body.prepend(root);
    const body = `Sat 26 Dec 2026, 05:00 PM IST · Coffee · MG Road, Bengaluru. Google Place ID ${id}. Google Maps https://www.google.com/maps/search/?api=1&query=Place+ID+${id}&query_place_id=${id}`;
    const clauses = [{text:'1. Who, and what this covers — One meeting arranged through DhaShu.'},
      {n:'2',title:'Time and place',body,text:'2. Time and place — '+body},
      {text:'3. Fees — Neither of you sends money to the other.'}];
    const data = {step:signed?'done':'playbook',complete:signed,partner_complete:signed,plan_id:'demo:1',clauses,document_sha256:'original'};
    const selected = {place_id:id,can_load:true};
    const current = {mode:'suggest',state:'booked',revision:3,selected};
    window.calls = [];
    window.maps = [];
    const ctx = {data,params:{planId:data.plan_id},safe:v=>String(v??''),run:fn=>fn(),
      patch:()=>{},refreshJourney:async()=>{},payments:{browser:{open:async ({url})=>window.maps.push(url)}},
      session:{get:async path=>{
        window.calls.push(path);
        return window.stale ? {...current,selected:{...selected,place_id:'another'}} : current;
      },post:async (path,body)=>{
        window.calls.push([path,body]);
        if (window.offline) throw Error('offline');
        return {...current,selected:{...selected,place_id:window.changed?'other':id,
          name:'Demo Garden Café',address:'Level 2, MG Road',attributions:[{provider:'Demo source'}]}};
      }}};
    root.innerHTML = screen.render(ctx);
    hydrateIcons(root);
    screen.bind(root,ctx);
  },{signed,id});
  const root = page.locator('#date-copy');
  if (signed) await root.getByText('Read your signed playbook').click();
  return root;
}

for (const signed of [false,true]) test(`${signed?'signed':'unsigned'} playbook links and export use one branch`,async ({page,context})=>{
  const root = await show(page,signed);
  await expect(root).not.toContainText('https://');
  await root.getByRole('button',{name:'About Google Place ID'}).click();
  await expect(page.getByRole('alertdialog')).toContainText('restaurant branch');
  await page.getByRole('button',{name:'Got it'}).click();
  expect(await page.evaluate(()=>window.calls)).toEqual([]);
  const refresh = root.getByRole('button',{name:'Refresh restaurant name'});
  await expect(root.locator('.place-ref [data-place-help] + [data-place-refresh] svg.icon-refresh')).toBeVisible();
  await refresh.click();
  await expect(refresh).toBeHidden();
  await expect(root).toContainText('Demo Garden Café');
  await expect(root).toContainText('Level 2');
  expect(await root.evaluate(r=>r.scrollWidth<=r.clientWidth)).toBe(true);
  await root.getByRole('link',{name:'Google Maps'}).click();
  await root.getByRole('link',{name:'Get directions'}).click();
  const urls = await page.evaluate(()=>window.maps);
  expect(new URL(urls[0]).searchParams.get('query_place_id')).toBe(id);
  expect(new URL(urls[1]).searchParams.get('destination_place_id')).toBe(id);
  const pending = page.waitForEvent('download');
  await root.getByText('Download playbook').click();
  const download = await pending;
  const html = await readFile(await download.path(),'utf8');
  const copy = await context.newPage();
  await copy.setContent(html);
  await expect(copy.locator('body')).toContainText(signed?'Your completed playbook':'Unsigned preview');
  await expect(copy.locator('body')).not.toContainText('https://');
  await expect(copy.locator('body')).not.toContainText('Demo Garden Café');
  expect(await copy.locator('a').evaluateAll(links=>links.map(a=>a.href))).toEqual(urls);
  const path = '/api/v1/date-plans/demo%3A1/restaurant';
  expect(await page.evaluate(()=>window.calls)).toEqual([path,[path+'/suggestions/details',{revision:3,place_id:id}]]);
  if (!signed) {
    await root.locator('#do-playbook').click();
    expect(await page.evaluate(()=>window.calls[2][1])).toEqual({step:'playbook',document_sha256:'original'});
  }
});

test('a changed branch or failed request cannot replace the agreed branch',async ({page})=>{
  const root = await show(page,true);
  const button = root.getByRole('button',{name:'Refresh restaurant name'});
  await page.evaluate(()=>window.stale=true);
  await button.click();
  expect(await page.evaluate(()=>window.calls.length)).toBe(1);
  await page.evaluate(()=>{window.stale=false;window.changed=true;});
  await button.click();
  await expect(root).toContainText('Name unavailable');
  await expect(root).not.toContainText('Demo Garden Café');
  await page.evaluate(()=>window.offline=true);
  await button.click();
  await expect(root).toContainText('Could not refresh');
  await expect(button).toBeEnabled();
  await expect(button.locator('svg.icon-refresh')).toBeVisible();
  await page.evaluate(()=>{window.offline=false;window.changed=false;});
  await button.click();
  await expect(root).toContainText('Demo Garden Café');
  await expect(button).toBeHidden();
  await expect(root.getByRole('link',{name:'Get directions'})).toHaveAttribute('href',new RegExp('destination_place_id='+id));
});
