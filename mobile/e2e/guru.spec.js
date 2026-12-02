// guru-batch: the redesigned Guru tab at 320 / 375 / 414 px — intro, header, next step,
// stage quick actions, Ask Guru, chat (send, reply, thinking, suggested replies, feedback),
// memories, clear chat, delete all, daily tip, checklist, Talk together labels, offline
// queue without duplicates, rate limit, coach/guided labels, tab badge, one loader.
// The preview transport is wrapped with a small Guru server mock (window.__guru).
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/guru/screens/';
const tabbar = (page) => page.locator('.p-tabbar');
const sheet = (page) => page.getByRole('alertdialog');

const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  const g = window.__guru = window.__guru || {stage: 'matching', ai: false, history: [], memories: [], remember: false, feedback: {}, ticks: {}, posts: [], discussions: [], shared: false, slow: 0, offline: false, limited: false};
  const topics = {matching: [['values','What matters to you?'],['matching','How matching works']], before_date: [['prepare','Prepare for your date'],['agreement','Know what you’re agreeing to'],['sharing','Share at your pace']]};
  const labels = {arrive:'Plan to arrive on time', venue:'Check the venue and time', friend:'Tell a friend where you will be', boundaries:'Know your boundaries before you go', phone:'Keep your phone away during the date', home:'Plan how you will get home'};
  const state = () => ({enabled: true, mode: g.ai ? 'ai' : 'guided', ai_available: g.ai, ai_consent: g.ai, history: g.history, memories: g.memories, remember: g.remember,
    topics: (topics[g.stage] || topics.matching).map(([id, label]) => ({id, label})),
    shared_topics: g.shared ? [{id: 'sharing', label: 'Share at your pace'}] : [], discussions: g.discussions, feedback: g.feedback, pending_job: null, ...(g.subscription ? {subscription: g.subscription} : {}),
    checklist: g.stage === 'before_date' ? {available: true, items: Object.keys(labels).map((key) => ({key, label: labels[key], done: !!g.ticks[key]}))} : {available: false, items: []}});
  const ok = (data) => ({status: 200, data: {data, error: null}});
  const fail = (status, code, message) => ({status, data: {data: null, error: {code, message}}});
  return async (path, method, body, ...rest) => {
    if (g.offline && path.includes('/guru/')) throw new Error('offline');
    if (g.slow && path.includes('/guru/private')) await new Promise((r) => setTimeout(r, g.slow));
    if (path.endsWith('/api/v1/guidance')) {
      const res = await base(path, method, body, ...rest);
      res.data.data.topic_stage = g.stage;
      return res;
    }
    if (path.endsWith('/guru/state')) return ok(state());
    if (path.endsWith('/guru/private')) {
      g.posts.push(body);
      if (body.action === 'message') {
        if (g.limited) return fail(429, 'rate_limited', 'Please pause before sending more messages.');
        if (g.history.some((m) => m.rid === body.request_id)) return ok(state());       // same request id: de-duplicated
        const at = new Date(Date.now()).toISOString();
        g.history.push({role: 'user', text: body.text, topic: body.topic, at, rid: body.request_id});
        g.history.push({role: 'guru', text: 'What would feel comfortable to you?', topic: body.topic, at: at.replace('Z', '1Z'), mode: g.ai ? 'ai' : 'guided'});
      }
      if (body.action === 'clear_history') g.history = [];
      if (body.action === 'memory_setting') { g.remember = body.enabled; if (!body.enabled) g.memories = []; }
      if (body.action === 'save_memory') { const m = g.memories.find((x) => x.id === body.memory_id); if (m) m.text = body.text; else g.memories.push({id: 'm' + (g.memories.length + 1), text: body.text}); }
      if (body.action === 'delete_memory') g.memories = g.memories.filter((x) => x.id !== body.memory_id);
      if (body.action === 'delete_private') { g.history = []; g.memories = []; g.remember = false; g.feedback = {}; g.ticks = {}; }
      return ok(state());
    }
    if (path.endsWith('/guru/feedback')) { g.feedback[body.message_at] = body.rating; g.lastReason = body.reason || null; return ok({saved: true, message_at: body.message_at, rating: body.rating}); }
    if (path.endsWith('/guru/checklist')) { if (method === 'PUT') Object.assign(g.ticks, body.ticks); return ok(state().checklist); }
    if (path.includes('/guru/discussions')) {
      if (path.endsWith('/guru/discussions')) g.discussions = [{id: 'd1', topic: body.topic, title: 'Share at your pace', status: 'active', revision: 1, prompt: 'What would you like each other to understand?', invited_by_me: true, my_perspective: '', partner_perspective: '', proposal: '', my_confirmed: false, partner_confirmed: false, both_responded: false}];
      else { const d = g.discussions[0]; d.revision += 1; if (body.action === 'perspective') d.my_perspective = body.text; g.lastShared = body; }
      return ok(state());
    }
    return base(path, method, body, ...rest);
  };
}`;
async function openGuru(page, setup = {}) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript((s) => { window.__guru = Object.assign({stage: 'matching', ai: false, history: [], memories: [], remember: false, feedback: {}, ticks: {}, posts: [], discussions: [], shared: false, slow: 0, offline: false, limited: false}, s); }, setup);
  await page.goto('/');
  await signInMember(page);
  await tabbar(page).getByRole('button', {name: 'Guru'}).click();
  await expect(page.locator('.guru-head')).toBeVisible();
}
const fits = async (page) => expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
async function shot(page, name, width) { await page.evaluate(() => document.activeElement?.blur?.()); await page.waitForTimeout(300); await fits(page); await page.screenshot({path: `${SHOTS}${name}-${width}.png`, fullPage: true}); }
const guru = (page) => page.evaluate(() => window.__guru);

for (const width of [320, 375, 414]) {
  test.describe(`${width}px`, () => {
    test.use({viewport: {width, height: 800}});

    // guru-testers (owner, 2 Dec): a listed tester in TEST billing sees Guru with a small label, never the paywall.
    test('tester access (test mode): Guru opens with the tester label and no subscribe paywall', async ({page}) => {
      await openGuru(page, {subscription: {required: false, state: 'tester', locked: false, tester: true}});
      await expect(page.locator('.guru-tester-pill')).toHaveText('Tester access (test mode)');
      await expect(page.locator('.guru-renew')).toHaveCount(0);
      await expect(page.getByRole('heading', {name: 'Subscribe to Guru'})).toHaveCount(0);
      await fits(page);
    });
    // guru-admin (owner, 2 Dec): free access given in admin, and Guru free for everyone (test and live).
    test('free access (admin gift): Guru opens with "Free access until …" and no subscribe paywall', async ({page}) => {
      await openGuru(page, {subscription: {required: false, state: 'free_access', locked: false, free_access: true, ends_at: Date.parse('2027-01-02T06:00:00Z') / 1000}});
      await expect(page.locator('.guru-free-pill')).toHaveText('Free access until 2 Jan 2027');
      await expect(page.locator('.guru-renew')).toHaveCount(0);
      await expect(page.getByRole('heading', {name: 'Subscribe to Guru'})).toHaveCount(0);
      await fits(page);
    });
    test('free for everyone: Guru opens with a small label and no price anywhere', async ({page}) => {
      await openGuru(page, {subscription: {required: false, state: 'free_for_all', locked: false, free_for_all: true}});
      await expect(page.locator('.guru-free-pill')).toHaveText('Free for everyone');
      await expect(page.locator('#app')).not.toContainText('₹199');
      await expect(page.getByRole('heading', {name: 'Subscribe to Guru'})).toHaveCount(0);
      await fits(page);
    });
    test('a gift that has ended: the normal subscribe offer is back', async ({page}) => {
      await openGuru(page, {subscription: {required: true, state: 'not_subscribed', locked: true, offer: {product: 'guru', amount: 19900, currency: 'INR', label: 'Guru'}}});
      await expect(page.getByRole('heading', {name: 'Subscribe to Guru'})).toBeVisible();
      await expect(page.locator('.guru-free-pill')).toHaveCount(0);
    });
    test('not a tester (test mode): the subscribe offer still shows', async ({page}) => {
      await openGuru(page, {subscription: {required: true, state: 'not_subscribed', locked: true, offer: {product: 'guru', amount: 19900, currency: 'INR', label: 'Guru'}}});
      await expect(page.getByRole('heading', {name: 'Subscribe to Guru'})).toBeVisible();
      await expect(page.locator('.guru-tester-pill')).toHaveCount(0);
    });

    test('first-time intro: three cards, skippable, shown once', async ({browser}) => {
      const ctx = await browser.newContext({viewport: {width, height: 800}, storageState: {cookies: [], origins: [{origin: 'http://127.0.0.1:5173', localStorage: [{name: 'dhashu.welcomeSeen', value: '1'}]}]}});
      const page = await ctx.newPage();
      await page.goto('/'); await signInMember(page);
      await tabbar(page).getByRole('button', {name: 'Guru'}).click();
      await expect(page.getByRole('heading', {name: 'Your private guide'})).toBeVisible();
      await shot(page, '01-intro', width);
      await page.getByRole('button', {name: 'Next'}).click();
      await expect(page.getByRole('heading', {name: 'Ask anything, privately'})).toBeVisible();
      await page.getByRole('button', {name: 'Next'}).click();
      await expect(page.getByRole('heading', {name: 'Grows with your journey'})).toBeVisible();
      await page.getByRole('button', {name: 'Start'}).click();
      await expect(page.locator('.guru-head')).toBeVisible();
      expect(await page.evaluate(() => localStorage.getItem('dhashu.guruIntroSeen'))).toBe('1');
      await tabbar(page).getByRole('button', {name: 'Home'}).click();
      await tabbar(page).getByRole('button', {name: 'Guru'}).click();
      await expect(page.locator('.guru-head')).toBeVisible();                 // not again
      await ctx.close();
    });

    test('layout: header, next step, stage quick actions, Ask Guru, tip; guided label when AI is off', async ({page}) => {
      await openGuru(page);
      await expect(page.locator('.guru-orb')).toHaveText('G');
      await expect(page.locator('.p-guru-role')).toHaveText('Your relationship guide');
      await expect(page.locator('.guru-stage-pill')).toHaveText('Dating · Getting started');
      await expect(page.getByRole('button', {name: 'Need help?'})).toBeVisible();
      await expect(page.locator('.guru-next h2')).toHaveText('Your next chapter starts here');
      await expect(page.getByText('Guru grows with your journey')).toBeVisible();
      const quick = page.locator('.guru-quick .guru-chip');
      await expect(quick).toContainText(['Open my Vision', 'Edit Stats', 'Chemistry']);
      for (const b of await quick.all()) expect((await b.boundingBox()).height).toBeGreaterThanOrEqual(44);
      await expect(page.locator('.guru-ask .p-quick-reply')).toHaveText(['What matters to you?', 'How matching works']);
      await expect(page.locator('.guru-tip')).toBeVisible();
      // quick-fixes bug 8 (owner, 2 Dec; deliberately reworded, same intent): the calm "not available" line.
      await expect(page.getByText('Coach replies are not available right now')).toBeVisible();
      // owner icon rule (1 Dec; deliberately changed): our SVG icon + the word, never emoji.
      await expect(page.locator('#guru-note')).toHaveText('Only you can see this');   // the compose note (the empty-chat hint also says it)
      await expect(page.locator('#guru-note svg.icon-lock')).toHaveCount(1);
      // quick-fixes bug 4 (owner, 2 Dec; deliberately changed, same intent: never a broken mic): the web uses the browser's
      // Web Speech where it exists; where it does not, the mic is disabled with a calm line (guru-quickfixes.spec.js).
      const mic = page.getByRole('button', {name: 'Speak your message'});
      await expect(mic).toBeVisible();
      if ((await mic.getAttribute('aria-disabled')) === 'true') await expect(page.locator('#guru-voice-note')).toHaveText("Voice input isn't available on this phone. You can type instead.");
      const chips = await page.locator('.guru-ask .p-quick-reply').first().boundingBox();
      expect(chips.x).toBeLessThan(40);                                                   // chips start at the left
      await shot(page, '02-guru-matching', width);
      await page.getByRole('button', {name: 'Hide today’s tip'}).click();
      await expect(page.locator('.guru-tip')).toHaveCount(0);
      // Quick action navigates (Edit Stats opens the Home Stats editor).
      await page.locator('.guru-quick').getByRole('button', {name: 'Edit Stats'}).click();
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Home');
    });

    test('chat: topic chip asks, reply bubble, suggested reply, feedback, character count', async ({page}) => {
      await openGuru(page, {ai: true});
      await page.locator('.guru-ask').getByRole('button', {name: 'How matching works'}).click();
      await expect(page.locator('.guru-msg.is-me .p-bubble-user')).toHaveText('How matching works');
      await expect(page.locator('.guru-msg.is-guru .p-bubble-guru')).toContainText('What would feel comfortable to you?');
      await expect(page.locator('.guru-mode')).toHaveText('Coach reply');                       // AI available
      await expect(page.getByText('Coach replies are not available right now')).toHaveCount(0);   // quick-fixes bug 8: reworded line
      await page.locator('.guru-suggestions .p-quick-reply').first().click();
      await expect(page.locator('#guru-message')).toHaveValue('Why do I see so few matches?');   // filled, not sent
      expect((await guru(page)).posts.filter((p) => p.action === 'message')).toHaveLength(1);
      await expect(page.locator('#guru-count')).toHaveText(`${'Why do I see so few matches?'.length}/800`);
      await page.getByRole('button', {name: 'Not helpful'}).click();
      await expect(page.getByRole('button', {name: 'Not helpful'})).toHaveAttribute('aria-pressed', 'true');
      await page.getByRole('button', {name: 'Too general'}).click();
      expect((await guru(page)).lastReason).toBe('Too general');
      await page.getByRole('button', {name: 'Send privately'}).click();
      await expect(page.locator('.guru-msg.is-me')).toHaveCount(2);
      await shot(page, '03-chat', width);
    });

    test('thinking dots are the only busy indicator while Guru replies', async ({page}) => {
      await openGuru(page, {slow: 1500});
      await page.locator('#guru-message').fill('Is it okay to ask about their family?');
      await page.getByRole('button', {name: 'Send privately'}).click();
      await expect(page.locator('.guru-typing')).toBeVisible();
      await expect(page.locator('button.is-busy')).toHaveCount(0);
      await expect(page.locator('.busy-bar')).toBeHidden();
      await expect(page.getByText('Sending…')).toBeVisible();
      await shot(page, '04-thinking', width);
      await expect(page.locator('.guru-typing')).toHaveCount(0, {timeout: 6000});
    });

    test('memories add / edit / delete (confirm), clear chat and delete all data (confirm)', async ({page}) => {
      await openGuru(page, {history: [{role: 'user', text: 'hello', topic: 'values', at: '2026-11-30T10:00:00Z'}, {role: 'guru', text: 'Hi there.', topic: 'values', at: '2026-11-30T10:00:01Z', mode: 'guided'}]});
      await page.getByText('What Guru remembers about you').click();
      await page.locator('#guru-remember').check();
      await page.getByLabel('New memory').fill('I prefer quiet places');
      await page.getByRole('button', {name: 'Add'}).click();
      await expect(page.getByLabel('Saved memory')).toHaveValue('I prefer quiet places');
      await page.getByLabel('Saved memory').fill('I prefer walks');
      await page.locator('.guru-memory-list').getByRole('button', {name: 'Save'}).click();
      await expect(page.getByLabel('Saved memory')).toHaveValue('I prefer walks');
      await page.locator('.guru-memory-list').getByRole('button', {name: 'Delete'}).click();
      await sheet(page).getByRole('button', {name: 'Delete'}).click();
      await expect(page.getByLabel('Saved memory')).toHaveCount(0);
      await page.locator('.guru-quick').getByRole('button', {name: 'Clear chat'}).click();
      await expect(sheet(page)).toContainText('Clear your chat?');
      await sheet(page).getByRole('button', {name: 'Clear chat'}).click();
      await expect(page.locator('.guru-msg')).toHaveCount(0);
      await page.getByRole('button', {name: 'Delete all my Guru data'}).click();
      await sheet(page).getByRole('button', {name: 'Delete everything'}).click();
      expect((await guru(page)).posts.at(-1)).toEqual({action: 'delete_private'});
    });

    test('before a date: checklist ticks are saved; Talk together labels what the partner sees', async ({page}) => {
      await openGuru(page, {stage: 'before_date', shared: true});
      await expect(page.locator('.guru-stage-pill')).toHaveText('Dating · Date coming up');
      await expect(page.getByRole('heading', {name: 'Date prep checklist'})).toBeVisible();
      await page.getByLabel('Plan to arrive on time').check();
      expect((await guru(page)).ticks).toEqual({arrive: true});
      await expect(page.getByLabel('Plan to arrive on time')).toBeChecked();
      await page.locator('.guru-quick').getByRole('button', {name: 'Talk together'}).click();
      await page.getByRole('button', {name: 'Invite partner'}).click();
      await expect(page.locator('.guru-shared-tag').first()).toHaveText('Your partner will see this');
      await page.locator('[data-shared-form="perspective"] textarea').fill('Sunday works better for me');
      await page.getByRole('button', {name: 'Share perspective'}).click();
      expect((await guru(page)).lastShared).toMatchObject({action: 'perspective', text: 'Sunday works better for me'});
      await shot(page, '05-before-date', width);
    });

    test('offline: the message waits and sends once when back online; rate limit uses the catalogue', async ({page}) => {
      await openGuru(page);
      await page.evaluate(() => { window.__guru.offline = true; });
      await page.locator('#guru-message').fill('Will this send later?');
      await page.getByRole('button', {name: 'Send privately'}).click();
      await expect(page.getByText('You’re offline. Your message will send when you’re back.')).toBeVisible();
      await shot(page, '06-offline', width);
      await page.evaluate(() => { window.__guru.offline = false; window.dispatchEvent(new Event('online')); });
      await expect(page.locator('.guru-msg.is-me .p-bubble-user')).toHaveText('Will this send later?');
      await page.evaluate(() => window.dispatchEvent(new Event('online')));     // a second "online" sends nothing more
      await page.waitForTimeout(300);
      expect((await guru(page)).history.filter((m) => m.role === 'user')).toHaveLength(1);
      await page.evaluate(() => { window.__guru.limited = true; });
      await page.locator('#guru-message').fill('One more');
      await page.getByRole('button', {name: 'Send privately'}).click();
      await expect(page.getByRole('alert')).toContainText('Please wait a moment');
    });

    test('tab badge: a dot on Guru for a new next step; opening Guru clears it', async ({page}) => {
      await openGuru(page);
      await tabbar(page).getByRole('button', {name: 'Home'}).click();
      await expect(tabbar(page).locator('.p-tab-badge')).toHaveCount(0);       // seen
      await page.evaluate(() => localStorage.setItem('dhashu.guruSeen', 'old-step'));
      await tabbar(page).getByRole('button', {name: 'Week'}).click();
      await expect(tabbar(page).getByRole('button', {name: /Guru/}).locator('.p-tab-badge')).toBeVisible();
      await tabbar(page).getByRole('button', {name: /Guru/}).click();
      await tabbar(page).getByRole('button', {name: 'Home'}).click();
      await expect(tabbar(page).locator('.p-tab-badge')).toHaveCount(0);
    });
  });
}
