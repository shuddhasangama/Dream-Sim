import {openChemistryActivity} from './fixtures/chemistry.js';
// Ramya tasks 1-11 in the preview app (mocked API) at 320, 375 and 414 px.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {signInMember, MEMBER_PHONE} from './fixtures/auth.js';

const fixture = JSON.parse(readFileSync(new URL('./fixtures/signup-options.json', import.meta.url), 'utf8'));

// Wraps the preview transport so a test can switch on a zero-match REACH answer or a
// network drop (window flags), exactly like reach-cycle.spec.js does.
async function wrapPreview(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + `
      export function previewTransport(){
        const base=baseTransport();
        return async (...args)=>{
          const [path]=args;
          if(window.__offline){
            if(path.endsWith('/auth/refresh'))throw new Error('offline');
            if(!path.includes('/auth/'))return {status:401,data:{data:null,error:{code:'authentication_required',message:'Sign in to continue.'}}};
          }
          const result=await base(...args);
          if(path.endsWith('/api/v1/reach')&&window.__zero&&result.data?.data){
            result.data.data.counts={...result.data.data.counts,mutual_open:0};
            result.data.data.zero_reason={code:'filters_too_narrow',message:'There are people here, but none fit your filters and theirs at the same time.',
              fixes:[{action:'open_filters',filter:'distance_km',label:'Loosen distance',adds:3},{action:'finish_verification',label:'Finish verification'}]};
          }
          return result;
        };
      }`});
  });
}

const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

async function signupHarness(page) {
  await page.evaluate(async (fixture) => {
    const {createSignup} = await import('/src/signup.js');
    const root = document.querySelector('#app'), safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
    let saved = {modern: true, version: 3, next_step: 0, values: {}, options: fixture.stats}, vision = {...fixture.vision, goals: []};
    window.signupRequests = [];
    const session = {catalog: async () => structuredClone(saved.options), get: async (path) => path.includes('/signup/state') ? structuredClone(saved) : path.endsWith('/profile/vision') ? structuredClone(vision) : {enabled: false, results: []},
      put: async (path, body) => { window.signupRequests.push({path, body}); if (path.endsWith('/vision/template')) { vision = {...vision, goals: Object.entries(body.pillars).map(([key, stance]) => ({key, stance})), template_key: body.template, schema_version: 2}; saved.next_step = 1; return vision; } saved = {...saved, next_step: 2}; return structuredClone(saved); }};
    let wizard; const paint = () => { root.innerHTML = wizard.render(); wizard.bind(root); }; const run = async (fn) => { try { await fn(); } catch (e) { window.lastError = e.message; } paint(); };
    wizard = createSignup({session, run, safe, finish: async () => {}}); await wizard.begin(); paint();
  }, fixture);
}

for (const width of [320, 375, 414]) {
  test.describe(`at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('bug-reach + bug-children: errors by the field and the Save button, focus, edits kept, Saved only after the server', async ({page}) => {
      await page.goto('/'); await signInMember(page);
      await page.locator('[data-ring="stats"]').click(); await page.locator('[data-open-editor]').click();
      const form = page.locator('#dashboard-stats-form');
    for(const key of ['basics', 'background', 'lifestyle'])await form.locator(`#dashboard-stats-form-${key} > summary`).click();
      // bug-children: the count only shows after "Yes"; "No" hides and clears it.
      // dec3 phone fixes (owner, 3 Dec; deliberately changed): "Already has children" is a two-chip choice, asked
      // only when the marital history is not "Never married".
      const chip = (name, value) => form.locator('label.chip-option', {has: page.locator(`input[name="${name}"][value="${value}"]`)});
      await chip('marital_history', 'Divorced').click();
      const count = form.locator('[name="children_count"]');
      await chip('has_children', 'No').click(); await expect(count).toBeHidden();
      await chip('has_children', 'Yes').click(); await expect(count).toBeVisible(); await count.fill('2');
      await chip('has_children', 'No').click(); await expect(count).toBeHidden(); await expect(count).toHaveValue('');
      // bug-reach: a server refusal shows next to the field AND above Save; focus moves there; edits stay.
      await form.locator('input[name="waist_in"]').fill('31');
      await form.locator('input[name="age"]').fill('150');
      await form.getByRole('button', {name: 'Save changes'}).click();
      await expect(page.locator('[data-error-for="age"]')).toContainText('Age must be between 21 and 75');
      await expect(form.locator('[data-form-status][role="alert"]')).toBeVisible();
      await expect(form.locator('input[name="age"]')).toBeFocused();
      await expect(form.locator('input[name="waist_in"]')).toHaveValue('31');
      await expect(page.getByText('Saved.', {exact: true})).toHaveCount(0);
      await form.locator('input[name="age"]').fill('31');
      await form.getByRole('button', {name: 'Save changes'}).click();
      await expect(form.locator('[data-form-status]')).toHaveText('Saved.');
      expect(await noOverflow(page)).toBe(true);
    });

    test('REACH keeps the zero count concise and offers manual filter review', async ({page}) => {
      await wrapPreview(page); await page.goto('/'); await page.evaluate(() => { window.__zero = true; });
      await signInMember(page);
      await page.locator('.p-tabbar').getByRole('button', {name: 'Reach', exact: true}).click();
      await expect(page.locator('[data-zero-reason]')).toHaveCount(0);
      await expect(page.locator('[data-reach-headline]')).toHaveText('0 people available');
      await page.locator('.reach-filter-review > summary').click();
      await page.getByRole('button',{name:'Adjust Distance',exact:true}).click();
      await expect(page.locator('.p-chip-sheet')).toBeVisible();
      expect(await noOverflow(page)).toBe(true);
    });

    test('bug-vision: Custom never asks for something hidden; Emotional is optional; the error names what is missing', async ({page}) => {
      await page.goto('/'); await signupHarness(page);
      await page.getByRole('button', {name: 'Customise your plan'}).click();
      // Emotional is a real, optional checkbox on Custom.
      const emotional = page.locator('input[data-signup-choice="Intimacy"][value="Emotional"]');
      await expect(emotional).toBeEnabled();
      for (const key of ['Kids', 'Cohabitate', 'Travel together']) {
        const box = page.locator(`input[data-signup-pillar="${key}"]`);
        if (await box.isChecked()) await box.click();
      }
      await expect(page.locator('[data-vision-needs]')).toContainText('Kids, Cohabitate or Travel');
      await page.getByRole('button', {name: 'Continue to Stats'}).click();
      await expect(page.locator('.signup-vision [role="alert"]')).toHaveText('Add at least one pillar: Kids, Cohabitate or Travel.');
      await page.locator('input[data-signup-pillar="Travel together"]').click();
      if (await emotional.isChecked()) await emotional.click();
      await page.getByRole('button', {name: 'Continue to Stats'}).click();
      const sent = await page.evaluate(() => window.signupRequests.find((r) => r.path.endsWith('/vision/template')).body);
      expect(sent.template).toBe('custom');
      expect(sent.pillars.Intimacy || []).not.toContain('Emotional');
      // Signup Stats never asks for a children count.
      await expect(page.locator('[name=children_count]')).toHaveCount(0);
      expect(await noOverflow(page)).toBe(true);
    });

    test('bug-chem: answers are words, the collapsed row says the answer', async ({page}) => {
      await page.goto('/'); await signInMember(page);
      await page.locator('[data-ring=chemistry]').click();
      await expect(page.locator('.p-fact-tile').first()).not.toContainText(/^(good|improve|maybe|no)$/);
      await page.locator('[data-open-editor=chemistry]').click();
      const row = page.locator('details.activity-row').first();
      await expect(row.locator('[data-activity-answer]')).toHaveText(/· (Already good|Want to improve|Maybe|Not for me|Choose your answer)/);
      await openChemistryActivity(page,row);
      await expect(row.locator('.bucket-glyph').first()).toHaveText(/[A-Za-z]{3,}/);
      expect(await noOverflow(page)).toBe(true);
    });

    test('perf-static: public lists are cached by ETag (304 keeps the copy)', async ({page}) => {
      await page.goto('/');
      const result = await page.evaluate(async () => {
        const {Session} = await import('/src/session.js'); const {previewTransport} = await import('/src/preview.js');
        const base = previewTransport(); const seen = [];
        const send = async (...a) => { const r = await base(...a); seen.push(r.status); return r; };
        let clock = 0;
        const s = new Session(send, {read: async () => null, write: async () => {}, clear: async () => {}}, () => clock);
        const first = await s.catalog('signup-options'); clock = 120000; const second = await s.catalog('signup-options');
        return {seen, same: JSON.stringify(first) === JSON.stringify(second), cities: first.cities.length};
      });
      expect(result).toEqual({seen: [200, 304], same: true, cities: 1});
    });

    test('vis-colours + vis-fonts: brand variables, DM Sans controls, Newsreader titles, no external fonts', async ({page}) => {
      const requests = []; page.on('request', (r) => requests.push(r.url()));
      await page.goto('/');
      const vars = await page.evaluate(() => ['warm-white', 'charcoal', 'terracotta', 'clay'].map((n) => getComputedStyle(document.documentElement).getPropertyValue('--brand-' + n).trim().toUpperCase()));
      expect(vars).toEqual(['#FCFBF9', '#25211F', '#9E4F35', '#F3DFD5']);
      await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(252, 251, 249)');
      await expect(page.locator('h1').first()).toHaveCSS('font-family', /Newsreader/);
      await expect(page.getByRole('button', {name: 'Log in'})).toHaveCSS('font-family', /DM Sans/);
      await expect(page.getByLabel('Phone number', {exact: true})).toHaveCSS('font-family', /DM Sans/);
      expect(requests.filter((u) => !u.startsWith('http://127.0.0.1:5173'))).toEqual([]);
      expect(await noOverflow(page)).toBe(true);
    });

    test('feat-session: a network drop shows Reconnecting and never signs out', async ({page}) => {
      await wrapPreview(page); await page.goto('/'); await signInMember(page);
      await expect(page.locator('.p-tabbar')).toBeVisible();
      await page.evaluate(() => { window.__offline = true; });
      await page.locator('.p-tabbar').getByRole('button', {name: 'Reach', exact: true}).click();
      await expect(page.locator('.reconnecting')).toContainText('Reconnecting', {timeout: 15000});
      await expect(page.locator('.p-tabbar')).toBeVisible();                    // still signed in
      await expect(page.getByLabel('Phone number', {exact: true})).toHaveCount(0);
      await page.evaluate(() => { window.__offline = false; });
      // The backoff retry recovers by itself: REACH loads and the banner clears.
      await expect(page.locator('.reach-review-heading')).toBeVisible({timeout: 10000});
      await expect(page.locator('.reconnecting')).toHaveCount(0);                 // the banner clears on the next good answer
      expect(await noOverflow(page)).toBe(true);
    });

    test('prd-waitlist: sign-up takes an invite code (link or typed); a bad code stops before the SMS', async ({page}) => {
      await page.goto('/?invite=ABCDE-23456');
      await expect(page.getByLabel('Invite code (optional)')).toHaveValue('ABCDE-23456');   // from the link
      await page.getByLabel('Invite code (optional)').fill('WRONG-CODE2');
      await page.getByLabel('Phone number', {exact: true}).fill(MEMBER_PHONE);
      await page.getByRole('button', {name: 'Send SMS code'}).click();
      // e2e-flow 4: shown in the error catalogue's words (title + one plain line), not the raw server text.
      await expect(page.getByRole('alert')).toContainText('Invite code not valid');
      await expect(page.getByRole('alert')).toContainText('wrong, used or expired');
      await expect(page.getByLabel('Verification code')).toHaveCount(0);
      await page.getByLabel('Invite code (optional)').fill('abcde-23456');                  // typed, any case
      await page.getByRole('button', {name: 'Send SMS code'}).click();
      await expect(page.getByText('Invite accepted for Bengaluru.')).toBeVisible();
      await page.getByLabel('Verification code').fill('123456');   // forms A2: submits itself at 6 digits
      await expect(page.getByLabel('Verification code')).toHaveCount(0);
      expect(await noOverflow(page)).toBe(true);
    });

    test('cq-applock: no lock switch without biometrics (the web preview has none)', async ({page}) => {
      await page.goto('/'); await signInMember(page);
      await page.locator('#profile-settings').click();
      await expect(page.getByRole('dialog', {name: 'Profile and settings'})).toBeVisible();
      await expect(page.locator('#app-lock')).toHaveCount(0);
      expect(await noOverflow(page)).toBe(true);
    });
  });
}
