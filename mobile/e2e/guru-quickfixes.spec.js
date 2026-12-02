// quick-fixes (owner, 2 Dec phone test) at 360 px: bug 9 a structured Guru reply renders as points
// (and stays safe), bug 8 the coach-replies card on top turns them on and hides, bug 4 voice input where it
// cannot work says so calmly (no red error). Guru's server is mocked in the preview transport; no AI call.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const REPLY = 'Here are a few ideas.\n\n- **Pick a calm place** to talk\n- Ask *one* open question\n- <img src=x onerror="window.__xss=1">\n\n1. Listen first\n2. Then share\n\nWhat feels right to you?';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  const g = window.__g;
  const state = () => ({enabled: true, mode: g.consent ? 'ai' : 'guided', ai_available: g.available, ai_consent: g.consent, history: g.history, memories: [], remember: false,
    topics: [{id: 'values', label: 'What matters to you?'}], shared_topics: [], discussions: [], feedback: {}, checklist: {available: false, items: []}, pending_job: null});
  const ok = (data) => ({status: 200, data: {data, error: null}});
  return async (path, method, body, ...rest) => {
    if (path.endsWith('/guru/state')) return ok(state());
    if (path.endsWith('/guru/private')) {
      g.posts.push(body);
      if (body.action === 'ai_setting') g.consent = body.enabled;
      if (body.action === 'message') {
        const at = new Date(Date.now()).toISOString();
        g.history.push({role: 'user', text: body.text, topic: body.topic, at});
        g.history.push(g.consent ? {role: 'guru', text: ${JSON.stringify(REPLY)}, topic: body.topic, at: at.replace('Z', '1Z'), mode: 'ai'}
          : {role: 'guru', text: 'Coach replies are off, so I can only ask the guided questions for this topic. Turn on coach replies to get a real answer to your question.', topic: body.topic, at: at.replace('Z', '1Z'), mode: 'guided', coach_off: true});
      }
      return ok(state());
    }
    return base(path, method, body, ...rest);
  };
}`;

async function openGuru(page, g, {noSpeech = false} = {}) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript(({g, noSpeech}) => {
    window.__g = {posts: [], history: [], ...g};
    if (noSpeech) { delete window.SpeechRecognition; delete window.webkitSpeechRecognition; Object.defineProperty(window, 'webkitSpeechRecognition', {value: undefined}); }
  }, {g, noSpeech});
  await page.goto('/');
  await signInMember(page);
  await page.locator('.p-tabbar').getByRole('button', {name: 'Guru'}).click();
  await expect(page.locator('.guru-head')).toBeVisible();
}
const send = async (page, text) => { await page.locator('#guru-message').fill(text); await page.getByRole('button', {name: 'Send privately'}).click(); };

test.describe('Guru quick fixes at 360 px', () => {
  test.use({viewport: {width: 360, height: 780}});

  test('bug 8: the coach card is on top, turns coach replies on and hides; bug 9: the reply reads as points', async ({page}) => {
    await openGuru(page, {available: true, consent: false});
    const card = page.locator('.guru-coach-card');
    await expect(card).toBeVisible();
    await expect(card).toContainText('Get real answers from Guru');
    const cardTop = await card.evaluate((e) => e.getBoundingClientRect().top);
    const chatTop = await page.locator('.guru-chat').evaluate((e) => e.getBoundingClientRect().top);
    expect(cardTop).toBeLessThan(chatTop);
    await card.getByRole('button', {name: 'Turn on coach replies'}).click();
    await expect(card).toHaveCount(0);
    expect(await page.evaluate(() => window.__g.posts.at(-1))).toEqual({action: 'ai_setting', enabled: true});
    await send(page, 'How do I start a hard talk?');
    const bubble = page.locator('.guru-msg.is-guru .guru-rich').last();
    await expect(bubble.locator('ul > li')).toHaveCount(3);
    await expect(bubble.locator('ol > li')).toHaveCount(2);
    await expect(bubble.locator('strong')).toHaveText('Pick a calm place');
    await expect(bubble.locator('em')).toHaveText('one');
    await expect(bubble).toContainText('<img src=x onerror="window.__xss=1">');     // shown as text, never run
    expect(await page.evaluate(() => window.__xss)).toBeUndefined();
    expect(await bubble.locator('img, script, a, iframe').count()).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    const marker = await bubble.locator('ul > li').first().evaluate((li) => getComputedStyle(li, '::marker').color);
    expect(marker).toBe('rgb(158, 79, 53)');                                          // terracotta markers
    await page.screenshot({path: test.info().outputPath('guru-formatted-360.png'), fullPage: true});
  });

  test('bug 8: Not now hides the card for the session; a free question with coach replies off offers Turn on', async ({page}) => {
    await openGuru(page, {available: true, consent: false});
    await page.getByRole('button', {name: 'Not now'}).click();
    await expect(page.locator('.guru-coach-card')).toHaveCount(0);
    await send(page, 'What should I wear?');
    const last = page.locator('.guru-msg.is-guru').last();
    await expect(last).toContainText('Coach replies are off');
    await expect(last).not.toContainText('Your notes are saved here');
    await expect(page.locator('.guru-coach-card')).toHaveCount(0);                    // still hidden after a re-render
    await last.getByRole('button', {name: 'Turn on coach replies'}).click();
    await expect.poll(() => page.evaluate(() => window.__g.consent)).toBe(true);
  });

  test('bug 4 / bug 8: no speech service and AI not configured: calm lines, never a red error', async ({page}) => {
    await openGuru(page, {available: false, consent: false}, {noSpeech: true});
    await expect(page.getByText('Coach replies are not available right now. You can still use the guided topics.')).toBeVisible();
    await expect(page.locator('.guru-coach-card')).toHaveCount(0);
    const mic = page.locator('#guru-mic');
    await expect(mic).toBeVisible();
    await expect(mic).toHaveAttribute('aria-disabled', 'true');
    await expect(page.locator('#guru-voice-note')).toHaveText("Voice input isn't available on this phone. You can type instead.");   // shown at once
    await mic.click({force: true});                                                     // a tap anyway: the same calm line, nothing else
    await expect(page.locator('#guru-voice-note')).toHaveText("Voice input isn't available on this phone. You can type instead.");
    await expect(page.locator('.notice.is-error, [role="alert"].is-error, .error-message')).toHaveCount(0);
    expect(await page.locator('#guru-message').inputValue()).toBe('');                   // nothing typed or sent
    expect(await page.evaluate(() => window.__g.posts.filter((p) => p.action === 'message').length)).toBe(0);
  });
});
