// dec3 phone fixes (owner, 3 Dec): Stats / date preferences / Vision forms.
//  * "Where would you like to meet? (up to five)" at 360 px with a 130 % system font and long place names:
//    chips wrap in rows with small even gaps (they were full-width blocks with 14 px margins, the box pushed
//    off its text), the box sits centred beside the text, the "X of 5 chosen" count follows every tap.
//  * Home's Stats editor: multiple food budgets, "1 of 2 chosen" for religion, "Never married" hides children
//    (with a note), − / + steppers, a filter over long lists, the sticky Save bar; every value saves and reloads.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const PLACES = ['Indiranagar', 'Koramangala 5th Block', 'Whitefield (ITPL and Hope Farm) Main Road Extension', 'Jayanagar 4th Block', 'HSR Layout Sector 2',
  'Malleshwaram 18th Cross', 'Basavanagudi', 'Electronic City Phase 1', 'Sadashivanagar', 'Frazer Town', 'Ulsoor (Halasuru) Lake'];

async function showPrefs(page) {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async (PLACES) => {
    document.documentElement.style.fontSize = '130%';
    const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
    const m = await import('/src/datePreferences.js');
    const {syncChoices} = await import('/src/ui/choices.js');
    const app = document.querySelector('#app');
    app.innerHTML = m.render({values: {neighbourhoods: ['p2'], cuisine: [], budget: ['B1', 'B2']}, city: 'Bangalore', missing: [], labels: {},
      options: {neighbourhoods: PLACES.map((name, i) => ({id: 'p' + i, name})), diet: ['Vegan'], cuisine: ['Thai', 'Italian', 'Continental / European'], budget: ['B1', 'B2', 'B3', 'Any']}}, safe);
    m.bindLimits(app.querySelector('#date-prefs-form'));
    syncChoices(app);
  }, PLACES);
}

test.describe('date preferences at 360 px, font 130 %, long names', () => {
  test.use({viewport: {width: 360, height: 800}});
  test('the meet chips wrap cleanly with the count, and multiple budgets', async ({page}) => {
    await showPrefs(page);
    const group = page.locator('#date-prefs-meet');
    await page.locator('details.choice-dropdown:has(#date-prefs-meet) > summary').click();
    await expect(group.locator('.limit-count')).toHaveText('1 of 5 chosen');
    const layout = await group.evaluate((g) => {
      const W = document.documentElement.clientWidth;
      const chips = [...g.querySelectorAll('label.chip-option')].map((c) => {
        const b = c.getBoundingClientRect(), i = c.querySelector('input').getBoundingClientRect(), t = c.querySelector('.chip-text').getBoundingClientRect();
        return {top: b.top, bottom: b.bottom, left: b.left, right: b.right, h: b.height, inputMid: (i.top + i.bottom) / 2, mid: (b.top + b.bottom) / 2, gapToText: t.left - i.right, display: getComputedStyle(c).display};
      });
      const rows = [...new Set(chips.map((c) => Math.round(c.top)))].sort((a, b) => a - b);
      const gaps = []; for (let k = 1; k < chips.length; k++) if (chips[k].top > chips[k - 1].bottom - 1) gaps.push(chips[k].top - chips[k - 1].bottom);
      return {W, scroll: document.documentElement.scrollWidth, chips, rows: rows.length, gaps, wrap: g.querySelector('.chip-wrap').getBoundingClientRect().width};
    });
    expect(layout.scroll).toBeLessThanOrEqual(layout.W + 1);                                  // no sideways scroll
    for (const c of layout.chips) {
      expect(c.right).toBeLessThanOrEqual(layout.W + 1);
      expect(c.h).toBeGreaterThanOrEqual(44);
      expect(Math.abs(c.inputMid - c.mid)).toBeLessThanOrEqual(3);                           // the box is centred beside its text
      expect(c.gapToText).toBeGreaterThanOrEqual(4);                                          // and never under it
      expect(c.gapToText).toBeLessThanOrEqual(16);
      expect(c.display).toMatch(/flex|grid/);                                                     // never a full-width block
    }
    expect(Math.max(...layout.gaps)).toBeLessThanOrEqual(12);                                // small even gaps (was 28 px)
    expect(Math.min(...layout.chips.map((c) => c.right - c.left))).toBeLessThan(layout.wrap * 0.75);   // chips are as wide as their name, not full-width blocks
    expect(Math.max(...layout.chips.map((c) => c.h))).toBeGreaterThan(Math.min(...layout.chips.map((c) => c.h)));   // a long name wraps inside its chip (taller), never overflows
    // The count follows each tap; a 6th is undone with the gentle line.
    const chip = (i) => group.locator('label.chip-option').filter({has:page.locator('input[value="p'+i+'"]')});
    for (const i of [0,1,3,4]) await chip(i).click();
    await expect(group.locator('.limit-count')).toHaveText('5 of 5 chosen');
    await chip(5).click();
    await expect(group.locator('.limit-note')).toContainText('You can choose up to 5');
    await expect(group.locator('input:checked')).toHaveCount(5);
    for (const c of await group.locator('label.chip-option').all()) {
      await expect(c).toHaveClass(await c.locator('input').isChecked() ? /is-selected/ : /^(?!.*is-selected).*$/);
    }
    // Selected = charcoal fill with white text.
    expect(await chip(0).evaluate((c) => [getComputedStyle(c).backgroundColor, getComputedStyle(c).color])).toEqual(['rgb(37, 33, 31)', 'rgb(255, 255, 255)']);
    // Area search shows matching names while preserving selections outside the results.
    await group.locator('[data-chip-filter]').fill('frazer');
    await expect(group.locator('label.chip-option:visible')).toHaveText(['Frazer Town']);
    await expect(group.locator('input:checked')).toHaveCount(5);
    await group.locator('[data-chip-filter]').clear();
    await expect(group.locator('label.chip-option:visible')).toHaveCount(PLACES.length);
    const budget = page.locator('#date-prefs-budget');
    await expect(budget.locator('input:checked')).toHaveCount(2);
    await page.locator('details.choice-dropdown > summary').filter({hasText:'Food budget'}).click();
    await budget.locator('input[value="B3"]').check();
    await expect(budget.locator('input:checked')).toHaveCount(3);
    await budget.locator('input[value="Any"]').check();
    await expect(budget.locator('input:checked')).toHaveCount(1);
    await expect(budget.locator('input:checked')).toHaveValue('Any');
    await budget.locator('input[value="B1"]').check();
    await expect(budget.locator('input:checked')).toHaveValue('B1');
    await page.screenshot({path: '../dev-reports/signup-pay/dec3-meet-prefs-360-font130.png', fullPage: true});
  });
});

test.describe('Home › Stats editor', () => {
  test.use({viewport: {width: 375, height: 812}});
  test('never married hides children, multiple budgets, religion count, stepper, every value saves and reloads', async ({page}) => {
    await page.goto('/'); await signInMember(page);
    await page.locator('[data-ring="stats"]').click(); await page.locator('[data-open-editor]').click();
    const form = page.locator('#dashboard-stats-form');
    for(const key of ['date', 'background', 'lifestyle'])await form.locator(`#dashboard-stats-form-${key} > summary`).click();
    const chip = (name, value) => form.locator('label.chip-option', {has: page.locator(`input[name="${name}"][value="${value}"]`)});
    await expect(form.locator('[data-form-section]').first()).toBeVisible();
    // The compact Stats editor deliberately has no completion counter.
    await expect(form.locator('.form-progress')).toHaveCount(0);
    // Never married (the preview member): children is not asked, with a short note.
    await expect(form.locator('[data-has-children]')).toBeHidden();
    await expect(form.locator('[data-never-married-note]')).toBeVisible();
    await chip('marital_history', 'Divorced').click();
    await expect(form.locator('[data-has-children]')).toBeVisible();
    await expect(form.locator('[data-never-married-note]')).toBeHidden();
    await chip('marital_history', 'Never married').click();
    await expect(form.locator('[data-has-children]')).toBeHidden();
    // Religion: one or two, with the count.
    await expect(form.locator('#dashboard-stats-form-religion .limit-count')).toHaveText('1 of 2 chosen');
    await chip('religion', 'Muslim').click(); await chip('religion', 'Christian').click();
    await expect(form.locator('#dashboard-stats-form-religion .limit-count')).toHaveText('2 of 2 chosen');
    await expect(form.locator('input[name="religion"]:checked')).toHaveCount(2);
    await chip('religion', 'Christian').click().catch(() => {});
    await form.locator('details.choice-dropdown > summary').filter({hasText:'Food budget'}).click();
    const budgets = form.locator('input[name="budget"]');
    await expect(budgets.first()).toHaveAttribute('type', 'checkbox');
    await chip('budget', 'Any').click();
    await chip('budget', '₹4,000+').click();
    await expect(form.locator('input[name="budget"]:checked')).toHaveCount(1);
    // Stepper with its unit: + raises the weight by one.
    const weight = form.locator('input[name="weight_kg"]');
    const before = Number(await weight.inputValue() || 0);
    await form.getByRole('button', {name: 'More Weight'}).click();
    await expect(weight).toHaveValue(String(before ? before + 1 : 95));
    const saved = await weight.inputValue();
    await form.getByRole('button', {name: 'Save changes'}).click();
    await expect(form.locator('[data-form-status]')).toHaveText('Saved.');
    // Reload the editor: the values came back from the (mock) server.
    if (await page.locator('#p-close-editor').count()) await page.locator('#p-close-editor').click();
    await page.locator('[data-open-editor]').click();
    await expect(form.locator('input[name="budget"]:checked')).toHaveValue('₹4,000+');
    await expect(form.locator('input[name="budget"]:checked')).toHaveCount(1);
    await expect(form.locator('input[name="weight_kg"]')).toHaveValue(saved);
    await expect(form.locator('input[name="marital_history"]:checked')).toHaveValue('Never married');
    await expect(form.locator('[data-has-children]')).toBeHidden();
    await expect(page.locator('#dashboard-stats-form button[type=submit]')).toHaveCount(1);   // one Save, no duplicates
  });
});
