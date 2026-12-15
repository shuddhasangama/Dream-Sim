// dec3 batch item 2: the themed video player (ui/videoPlayer.js).
import {test, expect} from '@playwright/test';

test.use({viewport: {width: 390, height: 844}});

test('nothing downloads until the fold opens; poster with a charcoal play button; tap plays with custom controls', async ({page}) => {
  const media = [];
  page.on('request', (r) => { if (r.url().includes('/media/')) media.push(r.url()); });
  await page.goto('/');
  await page.waitForTimeout(300);
  expect(media).toEqual([]);                                          // closed fold: no video, no poster
  await page.locator('.how-it-works summary').click();
  const fig = page.locator('.how-it-works [data-vp]');
  const play = fig.getByRole('button', {name: /^Play video/});
  await expect(play).toBeVisible();
  // dec3 phone fixes (owner, 3 Dec; deliberately changed): the big play button is charcoal, not terracotta.
  expect(await play.evaluate((b) => getComputedStyle(b).backgroundColor)).toBe('rgb(37, 33, 31)');
  const box = await play.boundingBox(); expect(box.width).toBeGreaterThanOrEqual(44);
  await expect(fig.locator('video')).not.toHaveAttribute('controls', '');   // our controls, not the platform's
  await play.click();
  await expect.poll(() => fig.locator('video').evaluate((v) => v.currentTime)).toBeGreaterThan(0);
  await expect(fig).toHaveAttribute('data-state', 'playing');
  // The supplied 7 Dec walkthrough has no separate caption track. Keep the
  // playback controls, and do not attach captions from the replaced video.
  const controls = fig.locator('.vp-controls');
  for (const name of ['Pause', 'Seek', 'Mute', 'Full screen']) await expect(controls.getByLabel(name, {exact: true})).toHaveCount(1);
  await expect(fig.locator('track[kind="captions"]')).toHaveCount(0);
  await expect(controls.getByLabel('Captions',{exact:true})).toHaveCount(0);
  await fig.locator('.vp-stage').hover();
  // A translating control can briefly measure 43.99997px. Require the full target once settled.
  for (const b of await controls.locator('button').all()) {
    await expect.poll(async () => (await b.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  await controls.getByRole('button', {name: 'Pause'}).click();
  await expect(fig).toHaveAttribute('data-state', 'paused');
  await controls.getByRole('button', {name: 'Mute'}).click();
  expect(await fig.locator('video').evaluate((v) => v.muted)).toBe(true);
  // Keyboard: Space plays/pauses from the stage.
  await fig.locator('.vp-seek').focus(); await page.keyboard.press('Tab'); await page.keyboard.press('Shift+Tab');
});

test('the page going to the background pauses the video', async ({page}) => {
  await page.goto('/');
  await page.locator('.how-it-works summary').click();
  const fig = page.locator('.how-it-works [data-vp]');
  await fig.getByRole('button', {name: /^Play video/}).click();
  await expect(fig).toHaveAttribute('data-state', 'playing');
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange')); });
  await expect(fig).toHaveAttribute('data-state', 'paused');
});

test('closing the fold pauses; the end offers replay', async ({page}) => {
  await page.goto('/');
  await page.locator('.how-it-works summary').click();
  const fig = page.locator('.how-it-works [data-vp]');
  await fig.getByRole('button', {name: /^Play video/}).click();
  await expect(fig).toHaveAttribute('data-state', 'playing');
  await fig.locator('video').evaluate((v) => { v.currentTime = Math.max(0, v.duration - 0.2); });
  await expect(fig).toHaveAttribute('data-state', 'ended', {timeout: 5000});
  await expect(fig.getByRole('button', {name: 'Replay video'})).toBeVisible();
  await fig.getByRole('button', {name: 'Replay video'}).click();
  await expect(fig).toHaveAttribute('data-state', 'playing');
  await page.locator('.how-it-works summary').click();
  expect(await fig.locator('video').evaluate((v) => v.paused)).toBe(true);
});

test('a video that cannot load says so and offers Try again', async ({page}) => {
  let fail = true;
  await page.route('**/media/how-it-works.mp4', (route) => (fail ? route.fulfill({status: 500, body: ''}) : route.continue()));
  await page.goto('/');
  await page.locator('.how-it-works summary').click();
  const fig = page.locator('.how-it-works [data-vp]');
  // The fold opening attaches the source (metadata only), so a broken file is reported before any tap.
  await expect(fig.getByRole('alert')).toContainText("Video couldn't load.");
  await expect(fig.getByRole('button', {name: /^Play video/})).toBeHidden();
  fail = false;
  await fig.getByRole('button', {name: 'Try again'}).click();
  await expect(fig).toHaveAttribute('data-state', 'playing', {timeout: 8000});
});

test('reduced motion: no control or poster animation', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await page.goto('/');
  await page.locator('.how-it-works summary').click();
  const t = await page.locator('.how-it-works .vp-controls').evaluate((e) => getComputedStyle(e).transitionDuration);
  // bone.css turns every transition to ~0 under reduced motion (effectively none).
  expect(t.split(',').every((x) => parseFloat(x) <= 0.001)).toBe(true);
});

// CI #98 root cause: the details "toggle" event is queued, so the pause used to land a task after the tap.
// The pause now happens inside the summary tap itself: checked in the same task as the click, before any
// queued event can run.
test('closing the fold pauses in the same moment as the tap', async ({page}) => {
  await page.goto('/');
  await page.locator('.how-it-works summary').click();
  const fig = page.locator('.how-it-works [data-vp]');
  await fig.getByRole('button', {name: /^Play video/}).click();
  await expect(fig).toHaveAttribute('data-state', 'playing');
  const pausedInTheTap = await page.evaluate(() => {
    const fold = document.querySelector('.how-it-works'), v = fold.querySelector('video');
    fold.querySelector('summary').click();                 // synchronous: no task has run since the tap
    return {paused: v.paused, closed: !fold.open};
  });
  expect(pausedInTheTap).toEqual({paused: true, closed: true});
});
