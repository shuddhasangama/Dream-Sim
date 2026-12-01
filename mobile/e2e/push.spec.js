// Push batch (375 px): the shared explainer asks once (brand sheet, no names or places promised on
// the lock screen), and Settings shows this phone's push state with at most one action. The web
// preview has no native push, so the explainer is driven through push.setup() with a fake plugin.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test.use({viewport: {width: 375, height: 800}});
const SHOTS = '../dev-reports/push/';

test('the explainer: our sheet first, then the system prompt; "Not now" is remembered', async ({page}) => {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  const first = page.evaluate(async () => {
    const push = await import('/src/push.js');
    const {confirmAction} = await import('/src/ui/confirmSheet.js');
    localStorage.removeItem('dhashu.push.asked');
    const calls = [];
    const plugin = {PushNotifications: {checkPermissions: async () => ({receive: 'prompt'}), requestPermissions: async () => { calls.push('system'); return {receive: 'granted'}; },
      addListener: async () => ({remove: async () => {}}), register: async () => { calls.push('register'); }, createChannel: async () => {}}};
    window.__push = {push, confirmAction, plugin, calls};
    return push.setup({load: async () => plugin, session: {post: async () => ({})}, ask: confirmAction});
  });
  const sheet = page.getByRole('alertdialog');
  await expect(sheet).toContainText('Turn on notifications?');
  await expect(sheet).toContainText('never shows names, places or private details');
  await page.screenshot({path: `${SHOTS}explainer-375.png`});
  for (const b of await sheet.getByRole('button').all()) expect((await b.boundingBox()).height).toBeGreaterThanOrEqual(44);
  await sheet.getByRole('button', {name: 'Turn on'}).click();
  expect(await first).toEqual({enabled: true, reason: 'ok'});
  expect(await page.evaluate(() => window.__push.calls)).toEqual(['system', 'register']);   // our sheet came first
  // Next launch: already asked, never asked again.
  const again = await page.evaluate(() => window.__push.push.setup({load: async () => ({PushNotifications: {...window.__push.plugin.PushNotifications, checkPermissions: async () => ({receive: 'prompt'})}}), session: {post: async () => ({})}, ask: window.__push.confirmAction}));
  expect(again.reason).toBe('not_asked');
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
});

for (const [state, text, action] of [
  [{serverEnabled: true, osState: 'denied'}, 'Push is off in your phone settings.', 'Open settings'],
  [{serverEnabled: true, osState: 'granted'}, 'Push notifications are on for this phone.', null],
  [{serverEnabled: true, osState: 'prompt'}, 'Push notifications are off for this phone.', 'Turn on notifications'],
  [{serverEnabled: false, osState: 'granted'}, 'Push notifications are not switched on yet.', null],
]) {
  test(`Settings push state: ${text}`, async ({page}) => {
    await page.goto('/');
    await page.getByLabel('Phone number').waitFor();
    await page.evaluate(async (state) => {
      const push = await import('/src/push.js');
      const settings = await import('/src/screens/settings.js');
      const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;');
      document.querySelector('#app').innerHTML = `<main class="container"><section class="card settings-group">${settings.pushLine({push: push.settingsState(state)}, safe)}</section></main>`;
    }, state);
    await expect(page.locator('#settings-push-state')).toContainText(text);
    if (action) {
      const button = page.getByRole('button', {name: action});
      await expect(button).toBeVisible();
      expect((await button.boundingBox()).height).toBeGreaterThanOrEqual(44);
    } else await expect(page.locator('#settings-push-state ~ button')).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

test('the real Settings screen shows the push line (web preview: works in the phone app)', async ({page}) => {
  await page.goto('/');
  await signInMember(page);
  await page.locator('[data-ring]').first().waitFor();
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://settings'})));
  await page.locator('#set-notifications').scrollIntoViewIfNeeded();
  await expect(page.locator('#settings-push-state')).toBeVisible();
  await page.screenshot({path: `${SHOTS}settings-375.png`, fullPage: true});
});
