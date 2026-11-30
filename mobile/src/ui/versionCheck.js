// e2e-flow 11: app version check. The server publishes a minimum supported version in
// the public, cacheable app config (GET /api/v1/catalog/app-config, env
// DHASHU_MIN_APP_VERSION). When this build is older, a friendly "Update DhaShu" screen
// is shown. Off when the value is unset; a failed check never blocks the app.

// Compares dotted versions numerically ("1.10.0" > "1.9.2"); missing parts count as 0.
export function compare(a, b) {
  const pa = String(a || '0').split('.').map((n) => parseInt(n, 10) || 0);
  const pb = String(b || '0').split('.').map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d > 0 ? 1 : -1;
  }
  return 0;
}

export function needsUpdate(current, minimum) {
  if (!minimum || !current) return false;          // off when unset
  return compare(current, minimum) < 0;
}

// The installed version: native app info first (real versionName/build), else the build's own.
export async function installedVersion({native, getInfo, fallback}) {
  if (native && getInfo) {
    try { const info = await getInfo(); return {version: info.version || fallback.version, build: info.build || fallback.build}; } catch { /* fall back */ }
  }
  return fallback;
}

export async function check({session, current}) {
  try {
    const config = await session.catalog('app-config', 10 * 60 * 1000);
    return {config, update: needsUpdate(current, config?.min_version)};
  } catch {
    return {config: null, update: false};          // never block on a failed check
  }
}

export function renderUpdate({storeUrl, safe, support}) {
  return `<main class="app-splash update-screen"><div class="app-splash-inner">
    <svg class="splash-logo" viewBox="22 22 56 56" aria-hidden="true"><path d="M34 28h14a22 22 0 0 1 0 44H34z" fill="none" stroke="currentColor" stroke-width="8"/><circle cx="46" cy="50" r="5" fill="#E8735A"/></svg>
    <h1 class="app-splash-title" id="update-title" tabindex="-1">Update DhaShu</h1>
    <p class="app-splash-text">A newer version of DhaShu is needed to continue. Updating keeps your account and progress.</p>
    ${storeUrl ? '<button type="button" id="update-open" class="primary">Update now</button>' : '<p class="app-splash-text">Open your app store and update DhaShu.</p>'}
    <p class="hint">Need help? Write to <a href="mailto:${safe(support)}">${safe(support)}</a></p>
  </div></main>`;
}
