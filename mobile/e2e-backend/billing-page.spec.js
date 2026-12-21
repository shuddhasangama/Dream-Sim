// dec-pay: the web paywall shows the SERVER's price, then opens the hosted checkout page (checkout_path),
// which form-posts to PayU. The page loads no checkout script of its own. The billing API, the hosted
// checkout page and PayU are stubbed in the browser: nothing reaches PayU.
import {test, expect} from '@playwright/test';
const BACKEND = 'http://127.0.0.1:5000';
const PURCHASE = {id: 'p1', label: 'Verification', product: 'verification', amount: 199900, status: 'quoted', payment_status: 'none', refund_status: 'none'};
const CHECKOUT_PATH = '/pay/checkout/' + 'stubtoken'.repeat(3);

async function paywall(page) {
  const calls = [], scripts = [], payu = [];
  page.on('request', (r) => { if (r.resourceType() === 'script') scripts.push(r.url()); });
  await page.route('**/api/v1/billing/**', async (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1/billing/', '');
    calls.push(route.request().method() + ' ' + path);
    const data = path === 'config' ? {mode: 'live', csrf: 'c', products: {verification: {label: 'Verification'}}}
      : path === 'quotes' ? PURCHASE
      : path.endsWith('/checkout') ? {...PURCHASE, status: 'checkout', checkout_path: CHECKOUT_PATH}
      : path.endsWith('/refresh') ? {...PURCHASE, status: 'paid', payment_status: 'captured'} : PURCHASE;
    await route.fulfill({json: {data, error: null}});
  });
  // The hosted checkout page (pay_api.py) posts a signed form to PayU; here a stub with the same shape.
  await page.route('**/pay/checkout/**', (route) => route.fulfill({contentType: 'text/html', body:
    `<!doctype html><form id="f" method="post" action="https://test.payu.in/_payment"><input name="txnid" value="dsp1"><input name="amount" value="1999.00"></form>`
    + `<script>document.getElementById('f').submit()</script>`}));
  await page.route('https://test.payu.in/**', (route) => {
    payu.push(route.request().postData());
    return route.fulfill({contentType: 'text/html', body: '<!doctype html><title>PayU test</title><p>PayU test page (stub)</p>'});
  });
  await page.request.post(BACKEND + '/login/test_owner');
  await page.goto(BACKEND + '/billing');
  return {calls, scripts, payu};
}

test('paywall: server price, then the hosted checkout page posts to PayU with that amount', async ({page}) => {
  const {calls, scripts, payu} = await paywall(page);
  await expect(page.locator('#mode')).toHaveText('Secure payment: you are charged the price shown.');
  await page.getByRole('button', {name: 'Review price'}).click();
  await expect(page.getByRole('button', {name: 'Pay ₹1999.00'})).toBeVisible();          // never a hard-coded ₹1
  await expect(page.locator('#status')).toContainText('Verification: ₹1999.00');
  await page.getByRole('button', {name: 'Pay ₹1999.00'}).click();
  await expect(page.getByText('PayU test page (stub)')).toBeVisible();
  expect(payu).toHaveLength(1);
  expect(new URLSearchParams(payu[0]).get('amount')).toBe('1999.00');
  expect(calls).toEqual(['GET config', 'POST quotes', 'POST purchases/p1/checkout']);
  // No third-party checkout script: only the paywall's own page (inline script) ran before PayU.
  expect(scripts.filter((u) => !u.startsWith(BACKEND))).toEqual([]);
});

test('back from PayU: nothing is assumed paid until Check payment asks the server', async ({page}) => {
  const {calls} = await paywall(page);
  await page.getByRole('button', {name: 'Review price'}).click();
  await page.getByRole('button', {name: 'Pay ₹1999.00'}).click();
  await expect(page.getByText('PayU test page (stub)')).toBeVisible();
  await page.goto(BACKEND + '/billing');                                     // the member comes back without paying
  await expect(page.locator('#status')).toContainText('Purchase: quoted');
  expect(calls).not.toContain('POST purchases/p1/refresh');
  await page.getByRole('button', {name: 'Check payment'}).click();
  await expect(page.locator('#status')).toContainText('Purchase: paid');
  expect(calls).toContain('POST purchases/p1/refresh');
});
