// signup-pay (owner, real phone, 1 Dec): Stats › Date preferences › "Where would you like to meet?"
// broke on the phone although the 320/375/414 browser check passed. These checks add the phone
// widths (360, 393) AND Android's large system font (html font-size 130%), and assert, for every
// option row of every choice list in Stats (sign-up and Home editor) and date preferences: no
// horizontal overflow, no two rows overlapping, the box and its label never overlap, the label is
// never broken mid-word, and every row is a 44 px target with a clear selected mark.
import {test, expect} from '@playwright/test';

const PLACES = ['Indiranagar', 'Koramangala 5th Block', 'Whitefield (ITPL and Hope Farm)', 'Jayanagar 4th Block', 'HSR Layout Sector 2',
  'Malleshwaram 18th Cross', 'Basavanagudi', 'Electronic City Phase 1', 'Sadashivanagar', 'Frazer Town', 'Ulsoor (Halasuru) Lake'];
const OPTIONS = {neighbourhoods_by_city: {Bangalore: PLACES.map((name, i) => ({id: 'p' + i, name}))}, cities: [{name: 'Bangalore'}], gender: ['Woman', 'Man'],
  fields: {religion: ['Hindu', 'Muslim', 'Christian', 'Sikh', 'Jain', 'Buddhist', 'Spiritual but not religious', 'Prefer not to say'],
    ethnicity: ['South Indian', 'North Indian', 'Northeast Indian', 'Anglo-Indian', 'Mixed heritage'], languages: ['Kannada', 'Tamil', 'Telugu', 'Malayalam', 'Hindi', 'English', 'Konkani'],
    cuisine: ['South Indian', 'North Indian', 'Pan-Asian', 'Continental / European', 'Mediterranean', 'Cafe and bakery'], budget: ['Under ₹500', '₹500–₹1,000', '₹1,000–₹2,000', 'Over ₹2,000']}, ranges: {}, health: {}};
const VALUES = {city: 'Bangalore', neighbourhoods: ['p2', 'p5'], religion: ['Spiritual but not religious'], cuisine: ['Continental / European']};
const PREFS = {values: {neighbourhoods: ['p2'], diet: '', cuisine: ['Pan-Asian'], budget: []},
  options: {neighbourhoods: PLACES.map((name, i) => ({id: 'p' + i, name})), diet: ['Vegetarian', 'Non-vegetarian', 'Eggetarian', 'Vegan'], cuisine: OPTIONS.fields.cuisine, budget: OPTIONS.fields.budget}};

async function show(page, which, scale) {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async ({which, OPTIONS, VALUES, PREFS, scale}) => {
    const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
    document.documentElement.style.fontSize = scale ? '130%' : '';
    const app = document.querySelector('#app');
    const {syncChoices} = await import('/src/ui/choices.js');      // what main.js runs after every render
    if (which === 'home') {                                          // Home › Stats editor (statsFields.editableFieldsForm)
      const m = await import('/src/statsFields.js');
      const rows = ['neighbourhoods', 'religion', 'languages', 'cuisine', 'budget'].map((key) => ({key, editable: true, value: VALUES[key] || []}));
      const options = {neighbourhoods: OPTIONS.neighbourhoods_by_city.Bangalore.map((p) => p.name), ...OPTIONS.fields};
      rows[0].value = ['Whitefield (ITPL and Hope Farm)'];
      app.innerHTML = `<main class="container"><section class="card">${m.editableFieldsForm({rows, options, ranges: {}}, safe, 'dashboard-stats-form')}</section></main>`;
      syncChoices(app); return;
    }
    if (which === 'prefs') { const m = await import('/src/datePreferences.js'); app.innerHTML = m.render(PREFS, safe); syncChoices(app); return; }
    const m = await import('/src/signupStats.js');
    app.innerHTML = `<main class="container">${m.render({data: {values: VALUES, options: OPTIONS}, safe})}</main>`;
    app.querySelectorAll('details').forEach((d) => { d.open = true; });
    syncChoices(app);
  }, {which, OPTIONS, VALUES, PREFS, scale});
}

async function checkRows(page) {
  const problems = await page.evaluate(() => {
    const out = [];
    const W = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth > W + 1) out.push(`page scrolls sideways: ${document.documentElement.scrollWidth} > ${W}`);
    const lists = [...document.querySelectorAll('fieldset, .multi-field')].filter((f) => f.querySelector('input[type=checkbox],input[type=radio]'));
    for (const list of lists) {
      const rows = [...list.querySelectorAll('label')].filter((l) => l.querySelector('input[type=checkbox],input[type=radio]'));
      const name = (list.querySelector('legend')?.textContent || '').trim().slice(0, 40);
      const boxes = rows.map((r) => ({r, b: r.getBoundingClientRect()}));
      for (const {r, b} of boxes) {
        const text = r.textContent.trim().slice(0, 30);
        if (b.right > W + 1 || b.left < -1) out.push(`${name} › "${text}" overflows (${Math.round(b.left)}–${Math.round(b.right)} of ${W})`);
        if (b.height < 44) out.push(`${name} › "${text}" is ${Math.round(b.height)} px tall (< 44)`);
        const input = r.querySelector('input').getBoundingClientRect();
        if (input.width > 32) out.push(`${name} › "${text}" checkbox is ${Math.round(input.width)} px wide (stretched)`);
        const range = document.createRange(); range.selectNodeContents(r);
        const textRects = [...range.getClientRects()].filter((t) => t.width > 1 && !(t.left >= input.left - 0.5 && t.right <= input.right + 0.5 && t.top >= input.top - 0.5 && t.bottom <= input.bottom + 0.5));
        if (textRects.some((t) => t.left < input.right - 1 && t.right > input.left + 1 && t.top < input.bottom - 1 && t.bottom > input.top + 1)) out.push(`${name} › "${text}" label text overlaps its checkbox`);
        // A word broken mid-letter: any single word wider than the row box would have to break.
        const words = r.textContent.trim().split(/\s+/);
        const probe = document.createElement('span'); probe.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap;font:inherit;width:max-content;min-width:0;max-width:none;padding:0'; probe.style.font = getComputedStyle(r).font; document.body.appendChild(probe);
        for (const w of words) { probe.textContent = w; if (probe.getBoundingClientRect().width > b.width - input.width - (parseFloat(getComputedStyle(r).columnGap) || 0) + 1) out.push(`${name} › "${w}" cannot fit its row (word would break)`); }
        probe.remove();
      }
      for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i].b, c = boxes[j].b;
        if (a.left < c.right - 1 && c.left < a.right - 1 && a.top < c.bottom - 1 && c.top < a.bottom - 1) out.push(`${name} › rows overlap: "${boxes[i].r.textContent.trim().slice(0, 20)}" / "${boxes[j].r.textContent.trim().slice(0, 20)}"`);
      }
      // Selected options are clearly marked: a class and a check icon, not colour alone.
      for (const {r} of boxes) {
        const on = r.querySelector('input').checked;
        if (on !== r.classList.contains('is-selected')) out.push(`${name} › "${r.textContent.trim().slice(0, 20)}" selected mark missing`);
      }
    }
    return out;
  });
  expect(problems, problems.join('\n')).toEqual([]);
}

for (const width of [320, 360, 375, 393, 414]) {
  for (const scale of [false, true]) {
    test.describe(`choice lists at ${width} px${scale ? ', font 130%' : ''}`, () => {
      test.use({viewport: {width, height: 800}});
      test('Stats (sign-up and Home editor): every option row fits, no overlap, selected is marked', async ({page}) => {
        await show(page, 'stats', scale);
        if (width === 360) await page.screenshot({path: `../dev-reports/signup-pay/${process.env.SHOT || "after"}-meet-stats-${width}${scale ? '-font130' : ''}.png`, fullPage: true});
        await checkRows(page);
      });
      test('Home › Stats editor: every option row fits, no overlap, selected is marked', async ({page}) => {
        await show(page, 'home', scale);
        if (width === 360) await page.screenshot({path: `../dev-reports/signup-pay/${process.env.SHOT || "after"}-meet-home-${width}${scale ? '-font130' : ''}.png`, fullPage: true});
        await checkRows(page);
      });
      test('Date preferences sheet: every option row fits, no overlap, selected is marked', async ({page}) => {
        await show(page, 'prefs', scale);
        if (width === 360) await page.screenshot({path: `../dev-reports/signup-pay/${process.env.SHOT || "after"}-meet-prefs-${width}${scale ? '-font130' : ''}.png`, fullPage: true});
        await checkRows(page);
      });
    });
  }
}
