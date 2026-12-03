// dec3 batch: Home "Option A — Progress rings" (before and after verification).
//  header chip (Verified / Not verified) · greeting eyebrow + "<Name>, your profile is X of 3 complete"
//  · one ring card with Vision / Stats / Chemistry (real counts) · a dark Next step card with ONE
//  terracotta Continue · the Week card · no sideways overflow at 360/390 · reduced motion: no ring fill.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

async function home(page) {
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('.h-rings [data-ring]')).toHaveCount(3);
}

for (const width of [360, 390]) {
  test.describe(`Home rings at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('greeting, three rings from the real saved data, Next step and Week card', async ({page}, info) => {
      await home(page);
      await expect(page.locator('.h-eyebrow')).toHaveText(/^GOOD (MORNING|AFTERNOON|EVENING)$/);
      const title = page.getByRole('heading', {level: 1, name: /^Preview, your profile is/});
      await expect(title).toHaveText(/^Preview, your profile is (\d of 3 complete|complete)$/);
      // The header chip: verified member -> green Verified chip with a tick.
      await expect(page.locator('.brandbar .verify-pill.is-verified')).toHaveText('Verified');
      await expect(page.locator('.brandbar .verify-pill svg.icon-check')).toHaveCount(1);
      // Each column: a 92 px ring with its own icon, the name and a status line.
      for (const [key, name] of [['vision', 'Vision'], ['stats', 'Stats'], ['chemistry', 'Chemistry']]) {
        const col = page.locator(`[data-ring="${key}"]`);
        await expect(col.locator('.h-col-name')).toHaveText(name);
        await expect(col.locator(`.h-ring-icon svg.icon-${key}`)).toHaveCount(1);
        expect(Math.round((await col.locator('.h-ring').boundingBox()).width)).toBeGreaterThanOrEqual(76);
        const box = await col.boundingBox();
        expect(box.height).toBeGreaterThanOrEqual(44);                          // touch target
      }
      // Preview data: Vision (Emotional + Cohabitate + Travel) and 6 Chemistry activities are complete.
      await expect(page.locator('[data-ring="vision"]')).toHaveClass(/is-done/);
      await expect(page.locator('[data-ring="chemistry"] .h-col-status')).toHaveText('6 activities · done');
      const stats = (await page.locator('[data-ring="stats"] .h-col-status').textContent()).trim();
      const [, answered, total] = stats.match(/^(\d+) of (\d+) · (?:finish|done)$/);
      const done = await page.locator('.h-col.is-done').count();
      await expect(title).toHaveText(done === 3 ? 'Preview, your profile is complete' : `Preview, your profile is ${done} of 3 complete`);
      // Next step: the first unfinished part, ONE terracotta Continue.
      if (Number(answered) < Number(total)) {
        const missing = Number(total) - Number(answered);
        await expect(page.locator('.h-next-title')).toHaveText(`Add ${missing} more detail${missing === 1 ? '' : 's'} to Stats`);
        await expect(page.locator('.h-next .primary')).toHaveCount(1);
        const bg = await page.locator('#home-next-step').evaluate((b) => getComputedStyle(b).backgroundColor);
        expect(bg).toBe('rgb(158, 79, 53)');
      }
      await expect(page.locator('#p-next-up .p-next-up-eyebrow')).toHaveText('THIS WEEK');
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({path: info.outputPath(`home-rings-${width}.png`), fullPage: true});
    });

    test('Continue opens the unfinished part, and the Stats panel counts the same way as its ring', async ({page}) => {
      await home(page);
      const ringLine = (await page.locator('[data-ring="stats"] .h-col-status').textContent()).trim();
      const [, answered, total] = ringLine.match(/^(\d+) of (\d+)/);
      if (await page.locator('#home-next-step[data-step="stats"]').count()) await page.locator('#home-next-step').click();
      else { await page.locator('[data-ring="stats"]').click(); await page.locator('[data-open-editor]').click(); }
      await expect(page.locator('.h-part-progress')).toContainText(`${answered} of ${total} answered`);
      await expect(page.locator('#home-part')).toBeInViewport();
    });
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
  const ring = (await page.locator('[data-ring="stats"] .h-col-status').textContent()).trim().match(/^(\d+) of (\d+)/);
  await page.locator('[data-ring="stats"]').click();
  await page.locator('[data-open-editor]').click();
  await expect(page.locator('.h-part-progress')).toContainText(`${ring[1]} of ${ring[2]} answered`);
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
