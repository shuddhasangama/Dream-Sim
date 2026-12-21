// markets-admin (owner, 2 Dec 12:15): Admin › City readiness as one compact table at 1280 / 1024 / 768 px.
// The real template, CSS and JS; the API is a small in-memory double that applies the same rule as the
// server (Live / Pause / un-pause need a reason; the routes are tested against a real database in
// test_admin_markets.py). Checks: every city, chips + filter, confirm + reason, Undo, Simulation tag,
// Recent changes, no per-card "Save readiness" buttons, 44 px switches, no sideways scroll.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const now = 1796000000;
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];
const CITIES = [['BLR', 'Bangalore', 3], ['DEL', 'Delhi', 0], ['BOM', 'Mumbai', 2], ['HYD', 'Hyderabad', 0], ['MAA', 'Chennai', 1], ['CCU', 'Kolkata', 0],
  ['PNE', 'Pune', 0], ['JAI', 'Jaipur', 0], ['CHD', 'Chandigarh', 0], ['COK', 'Kochi', 0], ['AMD', 'Ahmedabad', 0]];
const KEYS = ['discovery', 'verification', 'payments', 'restaurants', 'support', 'paused'];
const NEEDED = ['discovery', 'verification', 'payments', 'restaurants', 'support'];
const status = (m) => (m.paused ? 'paused' : NEEDED.some((k) => !m[k]) ? 'not_ready' : 'live');
const impactful = (a, b) => !!a.paused !== !!b.paused || (status(b) === 'live' && status(a) !== 'live');

function server() {
  const markets = Object.fromEntries(CITIES.map(([id, name, members]) => [id, {id, name, members, discovery: true, verification: true, payments: true,
    restaurants: id !== 'BLR', support: true, paused: id === 'DEL'}]));
  markets.HYD.payments = false;
  const posts = [];
  const view = (m) => ({...m, status: status(m), needs: m.paused ? [] : NEEDED.filter((k) => !m[k])});
  return {posts, handle(path, method, body) {
    if (path === '/api/session') return {email: 'owner@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
    if (path === '/api/reports/markets') {
      const order = {live: 0, not_ready: 1, paused: 2};
      const list = Object.values(markets).map(view).sort((a, b) => order[a.status] - order[b.status] || b.members - a.members || a.name.localeCompare(b.name));
      return {generated_at: now, markets: list, summary: {live: list.filter((m) => m.status === 'live').length, not_ready: list.filter((m) => m.status === 'not_ready').length, paused: list.filter((m) => m.status === 'paused').length},
        restaurant_simulation: true, rule: 'One row per city.', history: [{code: 'DEL', city: 'Delhi', changes: [{switch: 'paused', before: false, after: true}], status_before: 'live', status_after: 'paused',
          reason: 'Venue review this week.', by: 'owner@example.test', changed_at: now}]};
    }
    if (path === '/api/markets/readiness' && method === 'POST') {
      posts.push(body);
      const m = markets[body.code];
      if (impactful(m, body.values) && !(typeof body.reason === 'string' && body.reason.trim().length >= 10)) return {status: 400, json: {error: 'Give a reason of 10 to 300 characters for this change.', code: 'reason_required'}};
      const before = Object.fromEntries(KEYS.map((k) => [k, !!m[k]]));
      Object.assign(m, body.values);
      return {ok: true, market: view(m), before};
    }
    return {generated_at: now, rows: [], has_more: false};
  }};
}

async function open(page, api) {
  await page.route('**/admin-preview*', (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route('**/static/**', (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route('**/api/**', (r) => {
    const u = new URL(r.request().url());
    const out = api.handle(u.pathname, r.request().method(), r.request().postDataJSON?.() ?? null);
    return out && out.status ? r.fulfill({status: out.status, json: out.json}) : r.fulfill({json: out});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto('/admin-preview?s=markets');
  await expect(page.locator('.market-table')).toBeVisible();
}
const row = (page, name) => page.locator('tr.market-row').filter({has: page.locator('.market-city', {hasText: name})});
const sw = (page, name, label) => page.getByRole('switch', {name: label === 'paused' ? `${name} paused` : `${name} ${label} ready`});

for (const width of [1280, 1024, 768]) {
  test.describe(`city readiness at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('one compact table: every city, status, chips filter, no per-card save', async ({page}, info) => {
      await open(page, server());
      await expect(page.locator('tr.market-row')).toHaveCount(11);
      await expect(page.getByRole('button', {name: 'Save readiness'})).toHaveCount(0);
      await expect(page.locator('form.market-card')).toHaveCount(0);
      // live first, then by members, then name; paused last
      const names = await page.locator('tr.market-row .market-city > span').allTextContents();
      expect(names[0]).toBe('Mumbai'); expect(names.at(-1)).toBe('Delhi');
      await expect(row(page, 'Bangalore').locator('.market-state')).toHaveText('Not ready: needs Restaurants');
      await expect(row(page, 'Hyderabad').locator('.market-state')).toHaveText('Not ready: needs Payments');
      await expect(row(page, 'Delhi').locator('.market-state')).toHaveText('Paused');
      await expect(row(page, 'Mumbai').locator('.market-state')).toHaveText('Live');
      await expect(row(page, 'Mumbai').locator('.market-members')).toContainText('2');
      await expect(page.locator('.market-chip[data-filter="live"] strong')).toHaveText('8');
      await expect(page.locator('.market-chip[data-filter="not_ready"] strong')).toHaveText('2');
      await expect(page.locator('.market-chip[data-filter="paused"] strong')).toHaveText('1');
      await page.locator('.market-chip[data-filter="not_ready"]').click();
      await expect(page.locator('tr.market-row:visible')).toHaveCount(2);
      await expect(page.locator('.market-chip[data-filter="not_ready"]')).toHaveAttribute('aria-pressed', 'true');
      await page.locator('.market-chip[data-filter="not_ready"]').click();
      await expect(page.locator('tr.market-row:visible')).toHaveCount(11);
      await expect(row(page, 'Bangalore').locator('.market-sim')).toHaveText('Simulation');
      for (const box of await row(page, 'Bangalore').locator('.market-switch').all()) expect((await box.boundingBox()).height).toBeGreaterThanOrEqual(44);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      const history = page.locator('details.market-history');
      await expect(history).not.toHaveAttribute('open', '');
      await expect(history.locator('summary')).toHaveText('Recent changes (1)');
      await history.locator('summary').click();
      await expect(history).toContainText('Venue review this week.');
      await page.screenshot({path: info.outputPath(`city-readiness-${width}.png`), fullPage: true});
    });
  });
}

test.describe('saving (1280 px)', () => {
  test.use({viewport: {width: 1280, height: 900}});
  test('a simple switch saves at once and Undo restores it', async ({page}) => {
    const api = server(); await open(page, api);
    await sw(page, 'Chennai', 'support').click();
    await expect(row(page, 'Chennai').locator('.market-state')).toHaveText('Not ready: needs Support');
    await expect.poll(() => api.posts.length).toBe(1);
    expect(api.posts[0]).toEqual({code: 'MAA', values: {discovery: true, verification: true, payments: true, restaurants: true, support: false, paused: false}});
    const undo = page.locator('.market-undo button', {hasText: 'Undo'});
    await expect(undo).toBeVisible();
    await undo.click();
    await expect.poll(() => api.posts.length).toBe(2);
    expect(api.posts[1].values.support).toBe(true);
    expect(api.posts[1].reason).toBe('Undo: restored the previous setting.');
    await expect(row(page, 'Chennai').locator('.market-state')).toHaveText('Live');
  });

  test('turning a city Live asks to confirm with a reason; Cancel changes nothing', async ({page}) => {
    const api = server(); await open(page, api);
    await sw(page, 'Bangalore', 'restaurants').click();
    const confirm = page.locator('.market-confirm');
    await expect(confirm).toContainText('Bangalore will start weekly matches and dates. Continue?');
    await expect(sw(page, 'Bangalore', 'restaurants')).not.toBeChecked();         // nothing changes until confirmed
    expect(api.posts.length).toBe(0);
    await confirm.getByRole('button', {name: 'Cancel'}).click();
    await expect(confirm).toHaveCount(0);
    await sw(page, 'Bangalore', 'restaurants').click();
    // quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): the reason is optional and prefilled with a default,
    // so an empty reason is no longer refused; the owner's typed reason is still sent as typed.
    await expect(page.locator('.market-reason')).toHaveValue('City readiness changed by the owner');
    expect(api.posts.length).toBe(0);
    await page.locator('.market-reason').fill('Bangalore launch approved today.');
    await page.locator('.market-confirm').getByRole('button', {name: 'Make live'}).click();
    await expect(row(page, 'Bangalore').locator('.market-state')).toHaveText('Live');
    expect(api.posts.at(-1)).toMatchObject({code: 'BLR', reason: 'Bangalore launch approved today.'});
    await expect(page.locator('.market-undo')).toHaveCount(0);                    // impactful changes have no Undo
  });

  test('pausing and un-pausing confirm; Escape closes the confirm first', async ({page}) => {
    const api = server(); await open(page, api);
    await sw(page, 'Mumbai', 'paused').click();
    await expect(page.locator('.market-confirm')).toContainText('Pause Mumbai? No new matches or dates start; existing dates continue.');
    await page.locator('.market-reason').press('Escape');
    await expect(page.locator('.market-confirm')).toHaveCount(0);
    await expect(sw(page, 'Mumbai', 'paused')).not.toBeChecked();
    await sw(page, 'Delhi', 'paused').click();
    await expect(page.locator('.market-confirm')).toContainText('Un-pause Delhi? New matches and dates can start again.');
    await page.locator('.market-reason').fill('Venue review finished today.');
    await page.locator('.market-confirm').getByRole('button', {name: 'Un-pause city'}).click();
    await expect(row(page, 'Delhi').locator('.market-state')).toHaveText('Live');
    expect(api.posts.at(-1)).toMatchObject({code: 'DEL', reason: 'Venue review finished today.'});
  });

  test('a refused save rolls the switch back', async ({page}) => {
    const api = server(); await open(page, api);
    await page.route('**/api/markets/readiness', (r) => r.fulfill({status: 500, json: {error: 'The dashboard service could not save this.'}}));
    await sw(page, 'Pune', 'support').click();
    await expect(page.locator('#report-error')).toContainText('could not save');
    await expect(sw(page, 'Pune', 'support')).toBeChecked();
    await expect(row(page, 'Pune').locator('.market-state')).toHaveText('Live');
  });
});

test('manage areas inside City readiness without changing city switches',async({page})=>{
 const api=server(),original=api.handle;
 const areas=[{id:'mg-road',name:'MG Road',zone:'Central',landmark:'Church Street',lat:12.9756,lon:77.6067,active:true,signup:true,reach:true,booking:true,waitlist:true}];
 api.handle=(path,method,body)=>{
   if(path!=='/api/markets/BLR/neighbourhoods')return original(path,method,body);
   if(method==='POST'){
     const a=body.area;
     if(a.id)areas[0]=a;else areas.push({...a,id:'new-area'});
   }
   return {areas,revision:'r1',zones:['Central','East']};
 };
 await open(page,api);
 await page.getByRole('button',{name:'Manage neighbourhoods in Bangalore'}).click();
 const dialog=page.getByRole('dialog');
 await dialog.getByRole('searchbox').fill('Church');
 await dialog.getByRole('button',{name:'Edit MG Road'}).click();
 await dialog.getByLabel('Active',{exact:true}).uncheck();
 await dialog.getByRole('button',{name:'Save neighbourhood'}).click();
 await expect(dialog).toContainText('0 active');
 await dialog.getByText('+ Add neighbourhood').click();
 await dialog.getByLabel('Name',{exact:true}).fill('New area');
 await dialog.getByLabel('Latitude').fill('13.0123');
 await dialog.getByLabel('Longitude').fill('77.6789');
 await dialog.getByText('Save neighbourhood').click();
 await expect(dialog).toContainText('2 listed');
 await dialog.getByText('Close',{exact:true}).click();
 expect(api.posts).toHaveLength(0);
});
