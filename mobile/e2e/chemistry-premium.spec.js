// chemistry-ui (owner, 2 Dec): the premium Chemistry screen. No browser disclosure triangle or native
// select arrow, our chevron turns and says Show / Hide, answers are real radio groups (keyboard and
// tap), the counter + ring follow every answer, "Add your own" animates in, one Save enabled only
// when something changed, the unsaved-changes guard, skeleton -> content without a jump, and reduced
// motion. 320 / 375 / 414 px with large text (Android font scale 1.3). Preview data only.
import {test, expect} from '@playwright/test';
import {signInMember, signUpWithCode} from './fixtures/auth.js';

async function openChemistry(page) {
  await page.goto('/');
  await signInMember(page);
  await page.locator('[data-ring]').first().waitFor();
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://chemistry'})));
  await page.locator('[data-profile-details="chemistry"] > summary').click();
  await expect(page.locator('#activities-form')).toBeVisible();
  for(const button of await page.locator('.chem-group .chevron-btn').all()) if(await button.getAttribute("aria-expanded")==="false") await button.click();
}
const row = (page, name) => page.locator('details.activity-row').filter({has: page.locator('.activity-name', {hasText: new RegExp('^' + name + '$')})});
const large = (page) => page.addStyleTag({content: 'html{font-size:130%!important}'});

for (const width of [320, 375, 414]) {
  test.describe(`Chemistry premium at ${width} px, large text`, () => {
    test.use({viewport: {width, height: 820}});

    test('no default triangle or select arrow; chevron, radio groups, counter and ring', async ({page}) => {
      await openChemistry(page);
      await large(page);
      const main = page.locator('main');
      // Computed style: every summary has no list marker and no text glyph; nothing native-select here.
      const markers = await main.locator('summary').evaluateAll((all) => all.map((s) => ({
        list: getComputedStyle(s).listStyleType, after: getComputedStyle(s, '::after').content})));
      expect(markers.length).toBeGreaterThan(10);
      for (const m of markers) { expect(m.list).toBe('none'); expect(m.after).not.toMatch(/[⌃⌄›]/); }
      await expect(main.locator('select:visible')).toHaveCount(0);
      // Each activity card shows our icon and a chevron.
      await expect(row(page, 'Cooking').locator('.activity-icon svg.icon-cook')).toHaveCount(1);
      await expect(row(page, 'Cooking').locator('.summary-chevron svg.icon-expand')).toHaveCount(1);
      // Group chevron: 44 px, aria-expanded + aria-controls + label, rotates, body hides (inert).
      const button = page.locator('#chem-group-active button.chevron-btn');
      await expect(button).toHaveAccessibleName('Hide Active and sport');
      const box = await button.boundingBox();
      expect(box.width).toBeGreaterThanOrEqual(44); expect(box.height).toBeGreaterThanOrEqual(44);
      const body = page.locator('#' + await button.getAttribute('aria-controls'));
      await expect(button).toHaveAttribute('aria-expanded', 'true');
      const turned = () => button.locator('svg').evaluate((s) => getComputedStyle(s).transform);
      const openTurn = await turned();
      await button.click();
      await expect(button).toHaveAccessibleName('Show Active and sport');
      await expect(button).toHaveAttribute('aria-expanded', 'false');
      await expect(body).toHaveAttribute('inert', '');
      await page.waitForTimeout(300);
      expect(await turned()).not.toBe(openTurn);                                   // turned back (180°)
      await expect(row(page, 'Tennis')).toBeHidden();
      await button.click();
      await expect(button).toHaveAccessibleName('Hide Active and sport');
      await expect(button).toHaveAttribute('aria-expanded', 'true');
      await expect(row(page, 'Tennis')).toBeVisible();
      // Answers: a real radio group, chosen by tap and by arrow keys, never colour alone.
      const counter = page.locator('[data-chem-ring-num]');
      const count = async () => Number((await counter.textContent()).match(/^(\d+)/)[1]);
      const before = await count();
      const name = (await page.locator('details.activity-row:not(.is-chosen) .activity-name').first().textContent()).trim();
      const target = row(page, name);                                             // pinned: stays this row once chosen
      await target.locator('summary').click();
      const group = target.getByRole('radiogroup', {name: `${name}: your answer`});
      await expect(group).toBeVisible();
      expect(await target.locator('summary').evaluate((x) => getComputedStyle(x, '::after').content)).toMatch(/^(none|normal)$/);   // open: no old glyph
      const card = await target.boundingBox();
      for (const b of await target.locator('label, button:visible').evaluateAll((els) => els.map((e) => e.getBoundingClientRect().right))) expect(b).toBeLessThanOrEqual(card.x + card.width + 1);
      await group.locator('label.bucket-pick').first().click();                    // tap
      await expect(target).toHaveClass(/is-chosen/);
      await expect(group.locator('label.bucket-pick').first().locator('.answer-check svg')).toBeVisible();   // a check, not colour alone
      expect(await group.locator('label.bucket-pick').first().locator('.bucket-glyph').evaluate((g) => Number(getComputedStyle(g).fontWeight))).toBeGreaterThanOrEqual(700);
      await expect(counter).toHaveText(String(before + 1));
      await expect(page.locator('[data-chem-ring-num]')).toHaveText(String(before + 1));
      await expect(page.locator('[data-chem-ring-text]')).toHaveText(before + 1 >= 4 ? `${before + 1} chosen` : `${before + 1} of 4 chosen`);
      const pct = Math.min(100, Math.round(((before + 1) * 100) / 4));
      await expect(page.locator('[data-chem-ring-fill]')).toHaveAttribute('stroke-dasharray', `${pct} 100`);
      await group.locator('input[type=radio]').first().focus();
      await page.keyboard.press('ArrowRight');                                     // keyboard: next answer
      await expect(group.locator('input[type=radio]').nth(1)).toBeChecked();
      await expect(group.locator('input[type=radio]').first()).not.toBeChecked();
      // The group chip counts the chosen activities in that group.
      const chips = await page.locator('[data-collapsible-chip]').allTextContents();
      expect(chips.every((c) => /^\d+ chosen$/.test(c))).toBe(true);
      expect(chips.reduce((n, c) => n + Number(c.split(' ')[0]), 0)).toBe(before + 1);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });
  });
}

test.describe('Chemistry premium behaviour (375 px)', () => {
  test.use({viewport: {width: 375, height: 820}});

  test('Add your own animates in; Save only when changed; Saved moment; leave guard', async ({page}) => {
    await openChemistry(page);
    const save = page.getByRole('button', {name: 'Save chemistry'});
    await expect(save).toBeDisabled();
    await expect(page.locator('.chem-add-card')).toHaveCSS('border-top-style', 'dashed');
    await page.locator('#custom-activity').fill('Chess');
    await page.getByRole('button', {name: 'Add activity', exact: true}).click();
    const chess = row(page, 'Chess');
    await expect(chess).toHaveClass(/is-new/);
    expect(await chess.evaluate((r) => getComputedStyle(r).animationName)).toBe('chem-in');
    await expect(chess.locator('.activity-icon svg.icon-sparkle')).toHaveCount(1);
    await expect(page.locator('#chem-group-own')).toContainText('Chess');
    await expect(save).toBeEnabled();
    await chess.locator('summary').click();
    await chess.locator('label.bucket-pick').filter({has: page.locator('input[value=good]')}).click();
    // The sticky Save bar stays on screen while the list scrolls.
    await row(page, 'Cycling').scrollIntoViewIfNeeded();                        // reading the middle of the list
    const bar = await page.locator('.chem-savebar').boundingBox();
    expect(bar.y + bar.height).toBeLessThanOrEqual(820);
    await save.click();
    await expect(page.getByText('Saved.', {exact: true})).toBeVisible();
    await expect(page.locator('.chem-saved .chem-saved-check svg')).toHaveCount(1);
    await expect(save).toBeDisabled();
    // Unsaved-changes guard (unchanged rule, shared confirm sheet).
    await row(page, 'Hiking').locator('summary').click();
    await row(page, 'Hiking').locator('label.bucket-pick').filter({has: page.locator('input[value=maybe]')}).click();
    await page.locator('[data-ring=vision]').click();
    const sheet = page.getByRole('alertdialog');
    await expect(sheet).toContainText('Leave without saving?');
    await sheet.getByRole('button', {name: 'Keep editing'}).click();
    await expect(row(page, 'Hiking').locator('input[value=maybe]')).toBeChecked();
  });

  test('skeleton and content line up (no jump)', async ({page}) => {
    await openChemistry(page);
    const real = await page.evaluate(() => {
      const head = document.querySelector('.chem-head').getBoundingClientRect(), first = document.querySelector('.chem-groups .activity-row:not(.is-chosen):not([open])').getBoundingClientRect();
      return {headH: head.height, cardH: first.height};
    });
    const sk = await page.evaluate(async () => {
      const {skeleton} = await import('/src/ui/skeleton.js');
      const box = document.createElement('div'); box.className = 'container'; box.innerHTML = skeleton('chemistry');
      document.querySelector('main').prepend(box);
      const head = box.querySelector('.chem-sk-head').getBoundingClientRect(), card = box.querySelector('.chem-sk-card').getBoundingClientRect();
      const out = {headH: head.height, cardH: card.height}; box.remove(); return out;
    });
    expect(Math.abs(sk.cardH - real.cardH)).toBeLessThanOrEqual(6);
    expect(sk.headH).toBeGreaterThan(40);
    await expect(page.locator('[data-skeleton]')).toHaveCount(0);                  // one loader: none left on screen
  });

  test('sign-up step 3 has the same look', async ({page}) => {
    await page.goto('/');
    await page.getByRole('button', {name: 'Sign up', exact: true}).click();
    await signUpWithCode(page);
    await page.getByRole('button', {name: 'Family', exact: true}).click();
    await page.getByRole('button', {name: 'Continue to Stats'}).click();
    await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
    await expect(page.locator('.chem-title')).toHaveText('Chemistry');
    expect(await page.locator('.chem-title').evaluate((h) => getComputedStyle(h).fontFamily)).toContain('Newsreader');
    await expect(page.locator('.chem-savebar.is-onboarding')).toHaveCount(1);
    await expect(page.locator('.chem-group').first()).toBeVisible();
  });
});

test.describe('reduced motion', () => {
  test.use({viewport: {width: 375, height: 820}, reducedMotion: 'reduce'});
  test('no stagger, no turn animation, instant states', async ({page}) => {
    await openChemistry(page);
    expect(await page.locator('.chem-groups .activity-row').first().evaluate((r) => getComputedStyle(r).animationName)).toBe('none');
    const button = page.getByRole('button', {name: 'Hide Active and sport'});
    expect(await button.locator('svg').evaluate((s) => getComputedStyle(s).transitionDuration)).toBe('0s');
    expect(await page.locator('[data-chem-ring-fill]').evaluate((c) => getComputedStyle(c).transitionDuration)).toBe('0s');
    await button.click();
    await expect(page.getByRole('button', {name: 'Show Active and sport'})).toHaveAttribute('aria-expanded', 'false');
  });
});
