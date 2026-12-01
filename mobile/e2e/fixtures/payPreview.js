// signup-pay: the preview patch shared by the sign-up pay and bottom-gap specs. The preview API
// answers payments (no gateway is called); window.__payPreview sets the result; window.open is
// recorded, because on the web build the in-app browser (@capacitor/browser) opens there.
export const PAY_PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const store = globalThis.__payPreview || (globalThis.__payPreview = {});
    if (method === 'GET' && path === '/api/v1/verification/payment' && globalThis.__verifyPaid !== false) {
      const paid = ['paid', 'already_paid'].includes(store.verification);
      return {status: 200, data: {data: {required: true, enabled: true, flow: 'checkout', can_begin: paid, state: paid ? 'paid' : 'not_paid',
        amount: 199900, currency: 'INR', label: 'Verification', unlocks: 'Opens DigiLocker, the live face check and your background checks.',
        test_payment: true, mode: 'test', product: 'verification', links: {refund_policy: '/refund-policy', terms: '/terms', privacy: '/privacy'}}, error: null}};
    }
    if (method === 'GET' && path.startsWith('/api/v1/payments/offer/')) {
      const r = await base(path, method, ...rest);
      if (r?.data?.data) r.data.data.links = {refund_policy: '/refund-policy', terms: '/terms', privacy: '/privacy'};
      return r;
    }
    return base(path, method, ...rest);
  };
}`;
export async function patchPreview(page, patch = PAY_PATCH) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + patch});
  });
  await page.addInitScript(() => {
    window.__opened = [];
    window.open = (url) => { window.__opened.push(String(url)); return null; };
  });
}
