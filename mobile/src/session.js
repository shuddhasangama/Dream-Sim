export class ApiError extends Error {
  constructor(message, status = 0, code = '') { super(message); this.status = status; this.code = code; }
}

// The backend's 401 codes (auth.py). Only a refused SESSION signs the member
// out; APP_SESSION_REQUIRED means the session is still accepted by the API but
// one route needs the app's own sign-in, so the member stays signed in.
export const APP_SESSION_REQUIRED = 'app_session_required';
// Such a 401 becomes a 403 for the caller: every screen treats 401 as "sign in
// again", and this must never be that. The server's message is kept.
export function keptSession(e) {
  const error = new ApiError(e.message || 'This part of the app is unavailable for your session.', 403, APP_SESSION_REQUIRED);
  error.sessionKept = true;
  return error;
}

// feat-session: only these mean the server REALLY refused the session (sign in again).
// 401 with any code other than APP_SESSION_REQUIRED, or 403 with a refusal code.
// Everything else (offline/timeout = status 0, 5xx, 429) is a bad network or a busy
// server: the session is kept and retried.
export const REFUSAL_CODES = new Set(['authentication_required', 'account_locked', 'session_revoked']);
export function isRefusal(e) {
  if (e?.code === APP_SESSION_REQUIRED) return false;
  if (e?.status === 401) return true;
  return e?.status === 403 && REFUSAL_CODES.has(e?.code);
}
export function isTransient(e) {
  const status = e?.status ?? 0;
  return status === 0 || status === 429 || status >= 500;
}
export const RECONNECTING = 'reconnecting';

// Maps a thrown error to how the UI should react — the §3 status-code table
// (mobile-journey-build-spec.md) as pure data, independent of rendering, so
// it's testable without a DOM. raw() below always throws an ApiError (network
// failures included, as status 0), so status alone is enough to classify.
//   auth       — 401: refresh already happened (or just failed) inside
//                authed(); tell the user plainly and drop them back to sign-in.
//   conflict   — 409: already processed, or this client is stale. Never
//                retry the mutation — re-fetch state and say so plainly.
//   validation — 400 or 422 (cq-pydantic): the server's own message, verbatim. Never invented copy.
//   network    — connection/timeout (status 0): offer a retry, change nothing.
//   error      — anything else: the server's message as-is.
export function classify(e) {
  const message = e?.message || 'Something went wrong. Please try again.';
  const status = e?.status ?? 0;
  if (status === 401) return { kind: 'auth', message, retry: false };
  if (status === 409) return { kind: 'conflict', message: message || 'The state has changed. Review the refreshed screen.', retry: false };
  if (status === 400 || status === 422) return { kind: 'validation', message, retry: false };
  if (status === 0) return { kind: 'network', message, retry: true };
  return { kind: 'error', message, retry: false };
}

// No automatic mutation retries. Refresh is serialized. feat-session: the saved login
// is kept until the server answers; a refresh whose response was lost can be retried
// with the same token within the server's grace window (DHASHU_REFRESH_GRACE_SECONDS),
// so a bad network never signs the member out. Only a real refusal clears it.
export const REFRESH_BACKOFF_MS = [1000, 2000, 4000];
export const GET_RETRY_MS = [700, 1600];   // e2e-flow 13: reads retried twice on a bad network
export class Session {
  // cookieAuth: browser + local backend only (apiConfig kind 'local-proxy').
  // The local backend runs without secure sign-in and identifies the user by
  // its own same-origin session cookie (set at /pool). No tokens are created,
  // stored or sent in this mode; every other mode is unchanged.
  constructor(send, vault, now = () => Date.now(), {cookieAuth = false, sleep, backoff = REFRESH_BACKOFF_MS, onState, getRetryMs = GET_RETRY_MS} = {}) {
    this.send = send; this.vault = vault; this.now = now;
    this.tokens = null; this.flight = null; this.generation = 0;
    this.cookieAuth = cookieAuth === true;
    this.sleep = sleep || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
    this.backoff = backoff;
    this.getRetryMs = getRetryMs;
    this.onState = typeof onState === 'function' ? onState : () => {};
    this.state = 'online';
    this.catalogCache = new Map();   // perf-static: path -> {etag, data, at}; public lists only
    // Token rotation/revocation endpoints. Only the emulator dev build swaps
    // these (devLogin.js, local harness); every other build uses the real ones.
    this.paths = {refresh: '/api/v1/auth/refresh', logout: '/api/v1/auth/logout'};
    this.logoutAllPath = '/api/v1/auth/logout-all';   // e2e-flow 8 (the emulator harness has no equivalent)
  }
  async raw(path, method = 'GET', body, token) {
    // IDs contain ':' and '|'; screens may percent-encode those characters.
    // Keep requests within the API namespace, excluding traversal and URL syntax.
    if (typeof path !== 'string') throw new ApiError('Invalid API path.');
    const [pathname, query] = path.split('?');
    const pagingQuery = (/^\/api\/v1\/[a-z]+\/users$/.test(pathname) && /^page=[0-9]+$/.test(query||''))
      || (pathname === '/api/v1/discovery' && /^(?:passed_page|proposals_page)=[0-9]+(?:&(?:passed_page|proposals_page)=[0-9]+)*$/.test(query||''))
      || (/^\/api\/v1\/payments\/offer\/[a-z_]+$/.test(pathname) && /^reference=(?:[A-Za-z0-9_:|.-]|%3A|%7C){1,200}$/.test(query||''));   // which date or couple a payment is for
    if (query !== undefined && (method !== 'GET' || !pagingQuery))
      throw new ApiError('Invalid API path.');
    let decoded;
    try { decoded = decodeURIComponent(pathname); } catch { throw new ApiError('Invalid API path.'); }
    if (!/^\/api\/v1\/[a-zA-Z0-9/_:|%-]+$/.test(pathname)
        || !/^\/api\/v1\/[a-zA-Z0-9/_:|-]+$/.test(decoded)
        || /%2f/i.test(pathname)) throw new ApiError('Invalid API path.');
    let response;
    // e2e-flow 4/13: a failed request is marked as such (network / timeout), so the error
    // catalogue never mistakes it for a validation message. Same text and status as before.
    try { response = await this.send(path, method, body, token); }
    catch (e) {
      const timedOut = e?.name === 'AbortError' || /time ?out|timed out/i.test(String(e?.message || ''));
      throw new ApiError('Connection unavailable. Check your internet and try again.', 0, timedOut ? 'timeout' : 'network');
    }
    const envelope = response.data;
    if (response.status < 200 || response.status >= 300) {
      throw new ApiError(envelope?.error?.message || 'Request could not be completed.', response.status,
        typeof envelope?.error?.code === 'string' ? envelope.error.code : '');
    }
    if (!envelope || envelope.error !== null || !envelope.data) throw new ApiError('Unexpected server response.');
    if (this.state === RECONNECTING) this.setState('online');   // feat-session: the server answered again
    return envelope.data;
  }
  async requestCode(destination, signup=false) {
    if (!/^\+[1-9]\d{7,14}$/.test(destination)) throw new ApiError('Include the country code, for example +91 followed by your number.');
    return this.raw(signup?'/api/v1/auth/signup/request':'/api/v1/auth/request', 'POST', {channel: 'phone', destination});
  }
  // prd-waitlist: invite codes. The check is public and says only whether the code works
  // (and for which city); redeem links the signed-in account to its waitlist place.
  async checkInvite(code) { return this.raw('/api/v1/invites/check', 'POST', {code: String(code || '').trim()}); }
  async redeemInvite(code) { return this.post('/api/v1/invites/redeem', {code: String(code || '').trim()}); }
  async passwordLogin(identifier,password) {
    const epoch=this.generation;
    const result=await this.raw('/api/v1/auth/password/login','POST',{identifier,password});
    await this.accept(result,epoch);
  }
  async setPassword(password) {
    const epoch=this.generation;
    const result=await this.post('/api/v1/auth/password/set',{password});
    await this.accept(result,epoch);
  }
  async recoveryCode(destination) {
    return this.requestCode(destination);
  }
  async testerLogin(phone) {
    if (!/^\+[1-9]\d{7,14}$/.test(phone)) throw new ApiError('Include the country code.');
    const epoch = this.generation;
    const result = await this.raw('/api/v1/auth/tester', 'POST', {phone});
    await this.accept(result, epoch);
  }
  async verify(challenge_id, code) {
    if (!/^\d{4,10}$/.test(code)) throw new ApiError('Enter the code from your SMS.');
    const epoch = this.generation;
    const result = await this.raw('/api/v1/auth/verify', 'POST', {challenge_id, code});
    await this.accept(result, epoch);
  }
  async accept(value, epoch) {
    if (typeof value.access_token !== 'string' || typeof value.refresh_token !== 'string' || !Number.isFinite(value.expires_in)) throw new ApiError('Invalid sign-in response.');
    if (epoch !== this.generation) throw new ApiError('Sign-in was cancelled.');
    await this.vault.write(value.refresh_token);
    if (epoch !== this.generation) { await this.vault.clear(); throw new ApiError('Sign-in was cancelled.'); }
    this.tokens = {...value, expiresAt: this.now() + value.expires_in * 1000};
  }
  async restore() {
    if (this.cookieAuth) {
      try { await this.raw('/api/v1/me'); return true; }
      catch (e) { if (e.status === 401) return false; throw e; }
    }
    const stored = await this.vault.read();
    if (!stored) return false;
    // Signed in on this device; an access token is fetched now, or as soon as the
    // network allows (a bad network at start-up must not sign the member out).
    this.tokens = {refresh_token: stored, access_token: null, expiresAt: 0};
    try { await this.refresh(stored); }
    catch (e) { if (!isTransient(e)) throw e; }
    return true;
  }
  // feat-resume: called when the app returns to the foreground, before any private
  // screen is shown again. true = signed in with a usable access token (refreshed
  // first if it expired or is about to, while the app was away); false = sign in again.
  async resume(marginMs = 60000) {
    if (this.cookieAuth) {
      try { await this.raw('/api/v1/me'); return true; }
      catch (e) { if (e.status === 401) return false; throw e; }
    }
    if (this.flight) { try { await this.flight; } catch (e) { if (!isTransient(e)) return false; } }
    if (!this.tokens) return false;
    if (this.tokens.expiresAt < this.now() + marginMs) {
      // A refused refresh is "sign in again"; a bad network keeps the member signed in
      // (the screen shows "Reconnecting…" and retries).
      try { await this.refresh(); } catch (e) { if (!isTransient(e)) return false; }
    }
    return !!this.tokens;
  }
  setState(state) {
    if (state !== this.state) { this.state = state; this.onState(state); }
  }
  async refresh(stored) {
    if (this.flight) return this.flight;
    const epoch = this.generation;
    const refreshToken = stored || this.tokens?.refresh_token;
    this.flight = (async () => {
      try {
        if (!refreshToken) throw new ApiError('Please sign in again.', 401, 'authentication_required');
        for (let attempt = 0; ; attempt++) {
          try {
            const result = await this.raw(this.paths.refresh, 'POST', {refresh_token: refreshToken});
            await this.accept(result, epoch);
            this.setState('online');
            return;
          } catch (e) {
            if (epoch !== this.generation) throw e;                       // signed out meanwhile
            if (!isTransient(e) || attempt >= this.backoff.length) throw e;
            this.setState(RECONNECTING);
            await this.sleep(this.backoff[attempt]);
          }
        }
      } catch (e) {
        if (isTransient(e) && epoch === this.generation) {
          // Bad network or busy server: keep the session and the saved login.
          this.setState(RECONNECTING);
          throw new ApiError('Reconnecting… Check your internet; you are still signed in.', e.status || 0, RECONNECTING);
        }
        this.tokens = null; await this.vault.clear(); this.setState('online');
        throw new ApiError('Your session could not be renewed. Please sign in again.', 401, e.code || 'authentication_required');
      } finally { this.flight = null; }
    })();
    return this.flight;
  }
  // Shared by get/post/put/patch below — same proactive-refresh-before-expiry
  // and reactive-401-clears-session behaviour for every verb, so none of them
  // has to re-derive it. No retry here on any verb: a 401 means the session
  // is dead (refresh already happened above, or just failed), not something
  // worth replaying, and a mutation must never be silently replayed either
  // (see the class docstring — a lost response needs OTP again).
  // Exception: a 401 with code APP_SESSION_REQUIRED is one route refusing a
  // session the API still accepts (e.g. a side panel) — the session is kept
  // and the caller gets keptSession()'s 403 instead.
  async authed(path, method, body) {
    if (this.cookieAuth) {
      try { return await this.raw(path, method, body); }
      catch (e) { throw e.status === 401 && e.code === APP_SESSION_REQUIRED ? keptSession(e) : e; }
    }
    if (this.flight) { try { await this.flight; } catch (e) { if (!isTransient(e)) throw e; } }
    if (!this.tokens) throw new ApiError('Please sign in.', 401, 'authentication_required');
    if (this.tokens.expiresAt < this.now() + 30000) await this.refresh();
    try { return await this.raw(path, method, body, this.tokens.access_token); }
    catch (e) {
      if (e.status === 401 && e.code === APP_SESSION_REQUIRED) throw keptSession(e);
      if (!isRefusal(e)) throw e;
      // The server rejected the access token, so the request did not run. Refresh once
      // and retry it once; a refused refresh signs out (refresh() clears the session).
      if (e.status === 401 && this.tokens?.refresh_token) {
        await this.refresh();
        try { return await this.raw(path, method, body, this.tokens.access_token); }
        catch (again) {
          if (again.status === 401 && again.code === APP_SESSION_REQUIRED) throw keptSession(again);
          if (isRefusal(again)) { this.tokens = null; await this.vault.clear(); }
          throw again;
        }
      }
      this.tokens = null; await this.vault.clear();
      throw e;
    }
  }
  // perf-static: the public lists (GET /api/v1/catalog/<name>) are kept in memory for
  // maxAgeMs, then revalidated with If-None-Match (a 304 keeps the copy). Never used for
  // member data. A bad network falls back to the last good copy.
  async catalog(name, maxAgeMs = 60000) {
    if (!/^[a-z-]{1,40}$/.test(name)) throw new ApiError('Invalid list.');
    const path = '/api/v1/catalog/' + name;
    const hit = this.catalogCache.get(path);
    if (hit && this.now() - hit.at < maxAgeMs) return hit.data;
    let response;
    try { response = await this.send(path, 'GET', undefined, undefined, hit?.etag ? {'If-None-Match': hit.etag} : {}); }
    catch { if (hit) return hit.data; throw new ApiError('Connection unavailable. Check your internet and try again.', 0, 'network'); }
    if (response.status === 304 && hit) { hit.at = this.now(); return hit.data; }
    const envelope = response.data;
    if (response.status !== 200 || !envelope || envelope.error !== null || !envelope.data) {
      if (hit) return hit.data;
      throw new ApiError(envelope?.error?.message || 'Request could not be completed.', response.status, envelope?.error?.code || '');
    }
    const headers = response.headers || {};
    const etag = headers.ETag || headers.etag || headers.Etag || null;
    this.catalogCache.set(path, {etag, data: envelope.data, at: this.now()});
    return envelope.data;
  }
  // e2e-flow 13: a read that fails on the network (or a 502/503/504) is retried with
  // back-off. Only GETs: a change is never sent twice automatically.
  async get(path) {
    for (let attempt = 0; ; attempt++) {
      try { return await this.authed(path, 'GET'); }
      catch (e) {
        // speed-verify: a 503 that names a configuration state (auth_unavailable, guru_disabled…)
        // answers the same every time; retrying it only made screens wait 2.3 s for nothing.
        const busy503 = e?.status === 503 && (!e.code || ['service_busy', 'maintenance', 'not_ready'].includes(e.code));
        const retryable = (e?.status === 0 && (e.code === 'network' || e.code === 'timeout')) || [502, 504].includes(e?.status) || busy503;
        if (!retryable || attempt >= this.getRetryMs.length) throw e;
        await this.sleep(this.getRetryMs[attempt]);
      }
    }
  }
  async post(path, body) { return this.authed(path, 'POST', body); }
  async put(path, body) { return this.authed(path, 'PUT', body); }
  async patch(path, body) { return this.authed(path, 'PATCH', body); }
  async delete(path) { return this.authed(path, 'DELETE'); }
  // everywhere: e2e-flow 8 "Sign out of all devices" (revokes every session of this account).
  async logout({everywhere = false} = {}) {
    // Do not race logout against a pending rotation or permit it to resurrect UI.
    if (this.flight) { try { await this.flight; } catch {} }
    const token = this.tokens?.access_token;
    this.generation++; this.tokens = null;
    await this.vault.clear();
    if (this.cookieAuth) {
      // The backend's own web logout clears its session cookie.
      try { await this.send('/logout', 'POST'); return true; } catch { return false; }
    }
    if (token) {
      const path = everywhere && this.paths.logout === '/api/v1/auth/logout' ? this.logoutAllPath : this.paths.logout;
      try { await this.raw(path, 'POST', {}, token); }
      catch (e) { if (e.status !== 401) return false; }
    }
    return true;
  }
}
