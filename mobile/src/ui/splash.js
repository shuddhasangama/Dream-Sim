// ui-ux 1: first impression. The native splash (@capacitor/splash-screen) stays up
// until the web view has painted this in-app splash; the in-app splash then stays up
// while session.restore() and the first load run. The sign-in screen is shown ONLY
// after a real refusal (no saved login, or the server refused it) — never as a flash
// for a member whose saved session is still good, and never because the network is
// bad at start-up (that shows the "still signed in" offline view instead).

const LOGO = '<img class="splash-wordmark" src="/brand/dhashu-wordmark-20261209.png" alt="DhaShu" width="856" height="210">';

export function logo() { return LOGO; }

export function renderSplash(text = 'Checking your session…') {
  return `<main class="app-splash" aria-busy="true"><div class="app-splash-inner">${LOGO}
    <p class="app-splash-text" role="status">${text}</p></div></main>`;
}

// Which top-level view the app shows right now.
//   booting   start-up checks still running            -> 'splash'
//   bootError saved login kept, but the first load failed on the network -> 'offline'
//   signedIn  journey loaded                            -> 'app'
//   otherwise                                           -> 'signin'
export function bootView({booting, bootError, signedIn}) {
  if (booting) return 'splash';
  if (signedIn) return 'app';
  if (bootError) return 'offline';
  return 'signin';
}

export function renderBootOffline(message, safe, title = 'Can’t reach DhaShu') {
  return `<main class="app-splash is-offline"><div class="app-splash-inner">${LOGO}
    <h1 class="app-splash-title">${safe(title)}</h1>
    <p class="app-splash-text" role="alert">${safe(message || 'Check your connection.')} You are still signed in.</p>
    <button type="button" id="boot-retry" class="primary">Retry</button></div></main>`;
}

// Hide the native splash once the in-app splash is on screen. Safe on web (no plugin).
export async function hideNativeSplash(load = () => import('@capacitor/splash-screen')) {
  try { const {SplashScreen} = await load(); await SplashScreen.hide({fadeOutDuration: 200}); } catch { /* web or not installed */ }
}
