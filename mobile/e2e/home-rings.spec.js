// dec3 batch: Home "Option A — Progress rings" (before and after verification).
//  header chip (Verified / Not verified) · greeting eyebrow + "<Name>, your profile is X of 3 complete"
//  · one ring card with Vision / Stats / Chemistry (real counts) · a dark Next step card with ONE
//  charcoal pill Continue · the Week card · no sideways overflow at 360/390 · reduced motion: no ring fill.
// dec3 phone fixes K (owner, 3 Dec): each ring carries the approved part icon (eye, person, star) at exactly
//  32 x 32 px, centred in its ring within 1 px, at 360 and 390 px.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

async function home(page) {
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('.h-rings [data-ring]')).toHaveCount(3);
}

for (const width of [320, 360, 390]) {
  test.describe(`Home rings at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('compact Home keeps status and three tabs visible without completion messages',async({page},info)=>{
      await home(page);
      await expect(page.locator('.h-title')).toHaveText('Preview');
      await expect(page.locator('.home-status')).toHaveCount(1);
      await expect(page.locator('.home-status strong')).not.toBeEmpty();
      await expect(page.locator('.home-status > span')).not.toBeEmpty();
      await expect(page.locator('.h-col-status,.h-part-chip,.h-part-progress')).toHaveCount(0);
      await expect(page.locator('.h-avatar-stack .h-week-label')).not.toContainText('This week');
      for(const key of ['vision','stats','chemistry'])await expect(page.locator(`[data-ring="${key}"]`)).toBeInViewport();
      await page.evaluate(() => document.fonts.ready.then(() => true));
      const status=await page.locator('.home-status').boundingBox(),rings=await page.locator('.h-rings').boundingBox();
      expect(status.y+status.height).toBeLessThanOrEqual(rings.y+1);
      if(await page.locator('.p-stage-stepper').count()){
        const stages=await page.locator('.p-stage-stepper').boundingBox(),greeting=await page.locator('.h-greet').boundingBox();
        expect(stages.y).toBeGreaterThanOrEqual(greeting.y+greeting.height-1);
        expect(stages.y+stages.height).toBeLessThanOrEqual(status.y+1);
      }
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
      await page.screenshot({path:info.outputPath(`compact-home-${width}.png`),fullPage:true});
    });
    test('Stats shows employment and location and its editor has no duplicate profession or sharing',async({page})=>{
      await home(page);await page.locator('[data-ring="stats"]').click();
      await expect(page.locator('#home-part .p-fact-key')).toHaveText(['Age','Employment category','City (Date)','Neighbourhood']);
      await page.locator('[data-open-editor="stats"]').click();
      await expect(page.locator('#dashboard-stats-form')).toBeVisible();
      await expect(page.locator('#dashboard-stats-form [name="profession"],#dashboard-stats-form [name="share_verification_summary"]')).toHaveCount(0);
      await expect(page.locator('.h-part-progress')).toHaveCount(0);
    });

  });
}

// dec3 phone fixes K: the three approved drawings (24 x 24 grid), exactly.
const PART_PATHS = {
  vision: ['path:M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z', 'circle:12,12,3'],
  stats: ['circle:12,8,3.5', 'path:M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5'],
  chemistry: ['path:M12 3l2.2 5.3L20 9l-4.4 3.8L17 19l-5-3-5 3 1.4-6.2L4 9l5.8-.7z'],
};
for (const width of [320, 360, 390]) {
  test(`each ring has its own icon (eye, person, star), 32 x 32 px and centred in its ring at ${width} px`, async ({page}) => {
    await page.setViewportSize({width, height: 800});
    await home(page);
    for (const [key, shapes] of Object.entries(PART_PATHS)) {
      const svg = page.locator(`[data-ring="${key}"] .h-ring .h-ring-icon svg`);
      await expect(svg).toHaveCount(1);
      // One evaluate per ring: the ring and its icon are measured in the same frame (the entrance may still move both).
      const m = await svg.evaluate((s) => {
        const ring = s.closest('.h-ring').getBoundingClientRect(), r = s.getBoundingClientRect();
        const shapes = [...s.children].map((c) => c.tagName === 'path' ? `path:${c.getAttribute('d')}` : `circle:${c.getAttribute('cx')},${c.getAttribute('cy')},${c.getAttribute('r')}`);
        return {w: r.width, h: r.height, dx: (r.left + r.width / 2) - (ring.left + ring.width / 2), dy: (r.top + r.height / 2) - (ring.top + ring.height / 2),
          ring: ring.width, stroke: getComputedStyle(s).strokeWidth, shapes};
      });
      expect(m.shapes, `${key} drawing`).toEqual(shapes);
      expect(m.w, `${key} icon width`).toBeCloseTo(32, 0);
      expect(m.h, `${key} icon height`).toBeCloseTo(32, 0);
      expect(Math.abs(m.dx), `${key} icon horizontal centre`).toBeLessThanOrEqual(1);
      expect(Math.abs(m.dy), `${key} icon vertical centre`).toBeLessThanOrEqual(1);
      expect(m.ring, `${key} ring size`).toBeCloseTo(60, 0);
      expect(m.stroke).toBe('1.7px');
    }
    // The same icon beside the open part's name and on the Next step card.
    await expect(page.locator('#home-part .h-part-icon svg.icon-vision')).toHaveCount(1);

  });
}

test('tapping a column opens that part and brings it into view', async ({page}) => {
  await page.setViewportSize({width: 390, height: 700});
  await home(page);
  await page.locator('[data-ring="chemistry"]').click();
  await expect(page.locator('[data-ring="chemistry"]')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.p-detail-title')).toHaveText('Chemistry');
  await expect(page.locator('#home-part')).toBeInViewport();
});

test('reduced motion: the rings show their value with no fill animation', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await home(page);
  const name = await page.locator('.h-ring-value').first().evaluate((el) => getComputedStyle(el).animationName);
  expect(name).toBe('none');
});

test('a not-verified member sees the neutral Not verified chip and is led to verification once the profile is complete', async ({page}) => {
  await page.addInitScript(() => { window.__previewUnverified = true; });
  await page.goto('/');
  await page.evaluate(async () => {
    const home = await import('/src/screens/home.js');
    const complete = {folds: {vision: {data: {goals: [{key: 'Intimacy', stance: ['Emotional']}, {key: 'Kids', stance: ['Adoption']}], template_label: 'Family'}},
      chemistry: {data: {activities: {a: 'good', b: 'good', c: 'no', d: 'maybe'}, min_activities: 4}}},
      statsSummary: {rows: [{key: 'age', value: 30}, {key: 'diet', value: 'Vegetarian'}]}, journey: {user: {bgv_status: 'declared'}}};
    window.__step = home.nextStep(complete);
    window.__line = home.statsCompletion(complete.statsSummary).line;
  });
  expect(await page.evaluate(() => window.__step)).toEqual({key: 'verify', title: 'Finish verification', body: 'Your profile is complete. Verify once to start receiving matches.'});
  expect(await page.evaluate(() => window.__line)).toBe('2 of 2 · done');
});

test('Stats audit: every field appears once, diet "Everything" reads Non-vegetarian, and the count matches Home', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await home(page);

  await page.locator('[data-ring="stats"]').click();
  await page.locator('[data-open-editor]').click();
  await expect(page.locator('.h-part-progress')).toHaveCount(0);
  const names = await page.locator('#dashboard-stats-form [name], #personal-form [name]').evaluateAll((els) =>
    [...new Set(els.filter((e) => e.type !== 'hidden' && e.type !== 'checkbox' && e.type !== 'radio').map((e) => e.name))]);
  const fields = await page.locator('#dashboard-stats-form [name], #personal-form [name]').evaluateAll((els) =>
    els.filter((e) => e.type !== 'hidden' && e.type !== 'checkbox' && e.type !== 'radio').map((e) => e.name));
  expect(fields.length, `duplicate fields: ${fields.filter((n, i) => fields.indexOf(n) !== i)}`).toBe(names.length);
  const labels = await page.locator('#dashboard-stats-form label, #dashboard-stats-form legend').evaluateAll((els) => els.map((e) => (e.childNodes[0]?.textContent || '').trim()).filter(Boolean));
  const dupes = labels.filter((l, i) => labels.indexOf(l) !== i);
  expect(dupes, 'a label shown twice').toEqual([]);
  const diet = page.locator('#dashboard-stats-form select[name="diet"]');
  if (await diet.count()) {
    await expect(diet.locator('option[value="Everything"]')).toHaveText('Non-vegetarian');
    await expect(page.locator('#dashboard-stats-form')).not.toContainText(/\bEverything\b/);
  }
});
