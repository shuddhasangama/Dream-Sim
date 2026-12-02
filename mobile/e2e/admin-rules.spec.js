// quick-fixes item 19 (owner, 2 Dec): Admin › Verification rules. With the DEFAULT rules the page showed "Auto-pass
// clean results" OFF on Court, FIR and Employment although the server holds review = auto (the switch was bound
// inverted). This spec loads the real server answer (fixtures/rulesPage.json, captured from GET /api/reports/rules)
// and checks: every control shows the server's value, one change → the review sheet lists exactly that change with
// the impact, the authenticator code is required, the save declares only what was touched, History + Restore, and
// the switch rows line up (label left, switch right). 1280 and 1024 px. Mocked API only.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {openAdmin, go, SECTIONS} from './fixtures/adminMock.js';

const FIXTURE = JSON.parse(readFileSync(new URL('./fixtures/rulesPage.json', import.meta.url), 'utf8'));
const WORDS = {required: 'Required', optional: 'Optional', off: 'Off', auto: 'Auto-pass clean results', manual: 'Always review', salaried: 'Salaried only', everyone: 'Everyone', true: 'On', false: 'Off'};
const NAMES = {requirement: 'Requirement', review: 'Review', scope: 'Who', enabled: 'Final human approval'};
const LABEL = {court: 'Court record', fir: 'FIR', employment: 'Employment', documents: 'DigiLocker details match', final_approval: 'Final human approval'};
function diff(old, next) {                                     // the same lines the server's verification_rules.diff makes
  const out = [];
  for (const key of Object.keys(next)) for (const [field, value] of Object.entries(next[key])) {
    if (old[key]?.[field] !== value) out.push({step: LABEL[key] || key, key, field, setting: NAMES[field], from: WORDS[String(old[key]?.[field])], to: WORDS[String(value)]});
  }
  return out;
}

async function openRules(page, {history = []} = {}) {
  const state = await openAdmin(page, {sections: [...SECTIONS, 'rules']});
  const server = {page: {...JSON.parse(JSON.stringify(FIXTURE.page)), history}, saves: [], restores: []};
  await page.route('**/api/reports/rules**', (r) => r.fulfill({json: server.page}));
  await page.route('**/api/verification/rules/preview', (r) => {
    const body = r.request().postDataJSON();
    r.fulfill({json: {verify_now: 0, new_checks: [], cost_estimate_inr: 0, diff: diff(server.page.rules, body.rules)}});
  });
  await page.route('**/api/verification/rules', (r) => {
    const body = r.request().postDataJSON();
    if (!/^\d{6}$/.test(body.code || '')) return r.fulfill({status: 403, json: {error: 'Enter a current 6-digit code from your authenticator app.', code: 'totp_required'}});
    server.saves.push(body);
    return r.fulfill({json: {version: 1, rules: body.rules, diff: diff(server.page.rules, body.rules), applied: {verified: 0}}});
  });
  await page.route('**/api/verification/rules/restore', (r) => { server.restores.push(r.request().postDataJSON()); r.fulfill({json: {version: 2, applied: {verified: 0}}}); });
  await go(page, 'rules');
  await expect(page.locator('.rules-card[data-step="court"]')).toBeVisible();
  return {state, server};
}
const autoSwitch = (page, key) => page.locator(`.rules-card[data-step="${key}"] .rules-review input[role="switch"]`);

for (const width of [1280, 1024]) {
  test.describe(`Verification rules at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('default rules: auto-pass shows ON, final approval OFF, every card has our icon, rows line up', async ({page}) => {
      const {state} = await openRules(page);
      for (const key of ['court', 'fir', 'employment', 'documents']) {
        await expect(autoSwitch(page, key), key).toBeChecked();                       // server: review = auto
        await expect(page.locator(`.rules-card[data-step="${key}"] h3 svg.icon`), key).toHaveCount(1);
      }
      await expect(page.locator('.rules-card[data-step="final_approval"] input[role="switch"]')).not.toBeChecked();
      await expect(page.locator('.rules-card[data-step="documents"] h3 svg.icon')).toHaveClass(/icon-receipt/);
      await expect(page.locator('.rules-footer')).toHaveCount(0);                     // nothing changed yet
      // Each switch row: the label on the left, the switch at the right edge of its card.
      for (const key of ['court', 'final_approval']) {
        const card = await page.locator(`.rules-card[data-step="${key}"]`).boundingBox();
        const row = page.locator(`.rules-card[data-step="${key}"] .rules-switch`);
        const text = await row.locator('.rules-switch-text').boundingBox(), sw = await row.locator('input').boundingBox();
        expect(text.x).toBeLessThan(sw.x);
        expect(card.x + card.width - (sw.x + sw.width)).toBeLessThan(40);
        expect((await row.boundingBox()).height).toBeGreaterThanOrEqual(44);
      }
      await expect(page.locator('.rules-card[data-step="final_approval"] .rules-switch-text strong')).toHaveText('Final human approval');
      expect(state.errors).toEqual([]);
    });

    test('change one control: the sheet lists exactly that change and the impact, the code is required, the save declares only it', async ({page}) => {
      const {server} = await openRules(page);
      await autoSwitch(page, 'fir').click();                                          // FIR: Always review
      await expect(autoSwitch(page, 'fir')).not.toBeChecked();
      await page.locator('.rules-footer').getByRole('button', {name: 'Review changes'}).click();
      const sheet = page.locator('.rules-sheet');
      await expect(sheet.locator('.rules-change-count')).toHaveText('1 change');
      await expect(sheet.locator('.rules-diff li')).toHaveText(['FIR · Review: Auto-pass clean results → Always review']);
      await expect(sheet.locator('.rules-impact')).toContainText('Members verified by this change now: 0');
      await sheet.getByRole('button', {name: 'Confirm'}).click();                    // no code yet
      await expect(sheet.locator('[role="alert"]')).toContainText('6-digit code');
      expect(server.saves).toEqual([]);
      await sheet.locator('#rules-code').fill('123456');
      await sheet.getByRole('button', {name: 'Confirm'}).click();
      await expect.poll(() => server.saves.length).toBe(1);
      const body = server.saves[0];
      expect(body.changes).toEqual([{key: 'fir', field: 'review'}]);                  // only what was touched
      expect(body.rules.fir.review).toBe('manual');
      for (const key of ['court', 'employment', 'documents']) expect(body.rules[key].review).toBe('auto');   // untouched stay auto
      expect(Object.keys(body.rules).sort()).toEqual(['court', 'documents', 'employment', 'final_approval', 'fir']);   // every setting explicit
    });

    test('switching a control back leaves nothing to save; History and Restore', async ({page}) => {
      const v1 = {version: 1, created_at: 1796200000, created_by: 'owner@example.test', reason: 'Trial', rules: {...FIXTURE.page.rules, fir: {requirement: 'optional', review: 'auto'}},
        diff: [{step: 'FIR', key: 'fir', field: 'requirement', setting: 'Requirement', from: 'Required', to: 'Optional'}]};
      const {server} = await openRules(page, {history: [v1]});
      await autoSwitch(page, 'court').click(); await autoSwitch(page, 'court').click();
      await expect(page.locator('.rules-footer')).toHaveCount(0);
      await page.getByRole('tab', {name: 'History'}).click();
      const card = page.locator('.rules-version').first();
      await expect(card).toContainText('Version 1');
      await expect(card).toContainText('FIR · Requirement: Required → Optional');
      await card.getByRole('button', {name: 'Restore this version'}).click();
      const sheet = page.locator('.rules-sheet');
      await expect(sheet).toContainText('Restore version 1');
      await expect(sheet.locator('.rules-diff li')).toHaveText(['FIR · Requirement: Required → Optional']);
      await sheet.locator('#rules-code').fill('654321');
      await sheet.getByRole('button', {name: 'Confirm'}).click();
      await expect.poll(() => server.restores.length).toBe(1);
      expect(server.restores[0]).toMatchObject({version: 1, code: '654321'});
    });
  });
}
