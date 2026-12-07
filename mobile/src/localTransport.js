// Browser + local backend transport (apiConfig kind 'local-proxy', `npm run dev:local`).
//
// Requests stay same-origin (http://127.0.0.1:5173/...) and the Vite dev
// server forwards them to the local Flask backend, so the backend's session
// cookie works with no CORS change. Paths are relative only: this transport
// cannot reach any other origin. Never sends an Authorization header.
// e2e-flow 13: every request has a timeout (same 15 s as the native transport).
export const TIMEOUT_MS = 15000;
export function sameOriginTransport(fetchImpl = (...args) => fetch(...args), timeoutMs = TIMEOUT_MS) {
  return async (path, method = 'GET', data, _token, extra = {}) => {
    if (typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//')) throw new Error('Same-origin paths only.');
    const init = { method, credentials: 'same-origin', redirect: 'manual', headers: { Accept: 'application/json', 'X-DhaShu-Booking-Version': '1', ...extra } };
    if (data !== undefined && method !== 'GET') {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(data);
    }
    const controller = typeof AbortController === 'function' ? new AbortController() : null;
    if (controller) init.signal = controller.signal;
    const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
    let response;
    try { response = await fetchImpl(path, init); }
    finally { if (timer) clearTimeout(timer); }
    let body = null;
    try { body = response.status === 304 ? null : await response.json(); } catch { body = null; }
    const etag = response.headers?.get?.('ETag');
    return etag ? { status: response.status, data: body, headers: { ETag: etag } } : { status: response.status, data: body };
  };
}
