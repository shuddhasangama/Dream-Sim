// ui-ux 9: a friendly full-screen moment after a big step, with ONE next action.
// Moments are detected only from server data that has already changed (journey
// status, the week's date plan), never guessed from a button press.
export const MOMENTS = {
  signup_submitted: {title: 'Profile submitted', body: 'Thank you. Your identity and background checks are next. We will show your progress on the Verification step.', action: 'See verification', nav: 'verify', haptic: 'medium'},
  verified: {title: 'You are verified', body: 'Your checks are complete. Your weekly matches can now start.', action: 'Go to Home', nav: 'dashboard', haptic: 'medium'},
  welcome: {title: 'Welcome to DhaShu', body: 'Your profile is ready. Your weekly matches can now start.', action: 'Go to Home', nav: 'dashboard', haptic: 'medium'},
  lock_in: {title: 'It is a match', body: 'You both said yes. Choose your date preferences and a shared time next.', action: 'Plan your date', nav: 'week', haptic: 'medium'},
  back_to_matching: {title: 'Welcome back', body: 'Your cool-off has ended and you are back in matching. Go gently; your next matches arrive with the weekly round.', action: 'Go to Home', nav: 'dashboard', haptic: 'medium'},
  date_confirmed: {title: 'Your date is confirmed', body: 'You will both see the time and place in Week. Enjoy getting to know each other.', action: 'See your date', nav: 'week', haptic: 'medium'},
};

const eligible = (journey, key) => !!journey?.surfaces?.find((s) => s.key === key)?.eligible;

// prev/next: {journey, week}. Returns a MOMENTS key or null. Nothing on first load
// (prev.journey null): a moment marks a change the member just caused or saw happen.
export function detect(prev, next) {
  const a = prev?.journey, b = next?.journey;
  if (!a || !b) return null;
  if (a.user?.bgv_status !== 'verified' && b.user?.bgv_status === 'verified') return 'verified';
  // Background checks are switched off: the member is in, but never called verified.
  if (a.user?.cleared === false && b.user?.cleared && b.user?.bgv_status !== 'verified') return 'welcome';
  if (!a.user?.signup_submitted && b.user?.signup_submitted && !b.user?.cleared && b.user?.bgv_status !== 'verified') return 'signup_submitted';
  if (!eligible(a, 'calendar') && eligible(b, 'calendar')) return 'lock_in';
  const was = prev?.week?.date_plan?.status, now = next?.week?.date_plan?.status;
  if (prev?.week && was !== 'confirmed' && now === 'confirmed') return 'date_confirmed';
  return null;
}

const ICON = '<svg class="success-icon" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21" fill="none" stroke="currentColor" stroke-width="2.5"/><path d="m15 24.5 6 6 12-13" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>';

export function render(key, safe) {
  const m = MOMENTS[key];
  if (!m) return '';
  return `<main class="success-screen" aria-labelledby="success-title">${ICON}
    <h1 id="success-title" tabindex="-1">${safe(m.title)}</h1><p>${safe(m.body)}</p>
    <button type="button" id="success-next" class="primary" data-success-nav="${safe(m.nav)}">${safe(m.action)}</button></main>`;
}
