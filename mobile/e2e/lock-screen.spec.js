// quick-fixes item 13: the premium lock screen at 320 / 375 / 414 px and Android font scale 1.3. The app only
// locks on a phone (native), so the preview mounts the lock screen module on the real app page with the real
// CSS and a mocked biometric prompt. Checks: renders, nothing overflows, the Unlock button is >= 48 px, each
// state (checking / not unlocked / phone PIN / unlocked), Sign out asks first, reduced motion = no animation.
// Screenshots of each state go to dev-reports/quick-fixes/item-13/.
import {test, expect} from '@playwright/test';

const SHOTS = '../dev-reports/quick-fixes/item-13/';

async function mount(page, {verify = 'pending', available = true, name = 'Saravana Kumar'} = {}) {
  await page.goto('/');
  await page.getByLabel('Phone number').waitFor();
  await page.evaluate(async ({verify, available, name}) => {
    const lock = await import('/src/screens/lockScreen.js');
    const {confirmAction, PRESETS} = await import('/src/ui/confirmSheet.js');
    const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
    lock.resetForTests();
    const root = document.querySelector('#app');
    root.innerHTML = lock.render({name, safe, episode: 1});
    window.__lock = {verifies: 0, unlocked: 0, signOutConfirmed: null, release: null};
    lock.bind(root, {episode: 1, reducedMotion: () => matchMedia('(prefers-reduced-motion: reduce)').matches, haptic: () => {},
      wait: (ms) => new Promise((r) => setTimeout(r, ms)), isAvailable: async () => available,
      verify: () => { window.__lock.verifies += 1; if (verify === 'pending') return new Promise((r) => { window.__lock.release = r; }); return Promise.resolve(verify === 'ok'); },
      onUnlocked: async () => { window.__lock.unlocked += 1; },
      signOut: async () => { window.__lock.signOutConfirmed = await confirmAction(PRESETS.signOut); }});
  }, {verify, available, name});
}
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('.lock-inner *')].every((e) => e.getBoundingClientRect().right <= innerWidth + 1));

for (const width of [320, 375, 414]) {
  for (const scale of [1, 1.3]) {
    test.describe(`lock screen at ${width} px, font scale ${scale}`, () => {
      test.use({viewport: {width, height: 720}});
      test('renders every state without overflow, first name only', async ({page}) => {
        await mount(page);
        if (scale !== 1) await page.addStyleTag({content: `html{font-size:${scale * 100}%}`});
        await expect(page.locator('#lock-title')).toHaveText('Welcome back, Saravana');
        await expect(page.locator('.lock-screen')).not.toContainText('Kumar');
        await expect(page.locator('#lock-title')).toBeFocused();
        // The system prompt opened by itself once; the button shows Checking… and is disabled meanwhile.
        await expect(page.locator('#app-unlock')).toHaveText(/Checking…/);
        await expect(page.locator('#app-unlock')).toBeDisabled();
        expect(await page.evaluate(() => window.__lock.verifies)).toBe(1);
        expect(await noOverflow(page)).toBe(true);
        const box = await page.locator('#app-unlock').boundingBox();
        expect(box.height).toBeGreaterThanOrEqual(48);
        expect((await page.locator('#lock-signout').boundingBox()).height).toBeGreaterThanOrEqual(44);
        const tag = `${width}${scale !== 1 ? '-large' : ''}`;
        await page.screenshot({path: `${SHOTS}checking-${tag}.png`});
        // Cancelled: calm line, the button is back.
        await page.evaluate(() => window.__lock.release(false));
        await expect(page.locator('#lock-status')).toHaveText('Not unlocked. Try again.');
        await expect(page.locator('#app-unlock')).toBeEnabled();
        await page.screenshot({path: `${SHOTS}not-unlocked-${tag}.png`});
        expect(await noOverflow(page)).toBe(true);
      });
    });
  }
}

test.describe('lock screen flows (375 px)', () => {
  test.use({viewport: {width: 375, height: 720}});
  test('success animates open and hands over once; phone-PIN line when biometrics are gone', async ({page}) => {
    await mount(page, {verify: 'ok'});
    await expect.poll(() => page.evaluate(() => window.__lock.unlocked)).toBe(1);
    await expect(page.locator('.lock-screen')).toHaveAttribute('data-lock-state', 'success');
    await page.screenshot({path: `${SHOTS}unlocked-375.png`});
    await mount(page, {verify: 'no', available: false, name: ''});
    await expect(page.locator('#lock-title')).toHaveText('Welcome back');
    await expect(page.locator('#lock-status')).toHaveText('Use your phone PIN, or sign out and sign in again.');
    await page.screenshot({path: `${SHOTS}phone-pin-375.png`});
  });

  test('Sign out asks for confirmation first', async ({page}) => {
    await mount(page, {verify: 'no'});
    await page.locator('#lock-signout').click();
    await expect(page.getByRole('heading', {name: 'Sign out?'})).toBeVisible();
    await page.screenshot({path: `${SHOTS}sign-out-confirm-375.png`});
    await page.getByRole('button', {name: 'Cancel'}).click();
    await expect.poll(() => page.evaluate(() => window.__lock.signOutConfirmed)).toBe(false);
  });
});

test.describe('reduced motion', () => {
  test.use({viewport: {width: 375, height: 720}, reducedMotion: 'reduce'});
  test('nothing animates', async ({page}) => {
    await mount(page, {verify: 'no'});
    const names = await page.locator('.lock-glow, .lock-thread path, .lock-emblem, .lock-ring').evaluateAll((els) => els.map((e) => getComputedStyle(e).animationName));
    for (const n of names) expect(n).toBe('none');
    await expect(page.locator('#lock-status')).toHaveText('Not unlocked. Try again.');
  });
});
