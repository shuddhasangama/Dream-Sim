# Payments (Razorpay): settings, webhook, testing and going live

This is the reference for the app's payment flow (payments-verify). `docs/PAYMENTS_GO_LIVE.md` keeps the older audit and the web `/billing` page notes.

## What members pay (owner decision)

Each member pays **their own share**. Prices live in **one place**: `billing_catalog.PRODUCTS` (integer paise). `DHASHU_BILLING_PRICES_JSON` can override an amount without a code change.

| Product | Price | Scope | Opens | Server gate |
|---|---|---|---|---|
| `verification` | ₹1,999 once | the member | DigiLocker, live face check, background checks | `verification_payment.require_paid` → `digilocker_signup.create`, `self_signup` |
| `date_mechanics` | ₹999 per member per date | the pair's current date cycle | date planning (choosing times) once **both** have paid | `planning_service.availability` (both), `planning_service.confirm` (both), agreement (own) |
| `relationship_entry` | ₹999 per member | the pair | the relationship entry agreement once **both** have paid | `after_date_service.agreement` (relationship_entry) |
| `engagement_marriage` | ₹1,999 per member, once per couple | the couple | the engaged and married checkpoints once **both** have paid | `relationship_service.checkpoint_step` |
| `guru` | ₹199 a month, auto-renewing | the member | Guru chat and shared Guru discussions | `pay_service.require_guru` (guru_navigator) |

`engagement_marriage` keeps its `future_dependency: active_guru` tag. It is **descriptive only**: no gate reads it today, so paying for engagement + marriage does not require an active Guru subscription. If the owner wants that dependency enforced, it is a one-line check in `relationship_service.checkpoint_step`.

GST invoices are not issued (owner decision). Receipts say "Payment receipt. Not a tax invoice."

## Settings

| Setting | Values | Notes |
|---|---|---|
| `DHASHU_BILLING_MODE` | `disabled` (default), `test`, `live` (also the older `sandbox`, `live_pilot`) | **`test`**: Razorpay **test** keys, every member, **real catalogue prices**, a visible "Test payment" label on every pay screen and receipt; no real money moves. Allowed in production. **`live`**: real money, live keys. |
| `RAZORPAY_KEY_ID` | `rzp_test_…` in `test`; `rzp_live_…` in `live` | The **public** key id. It is the only key the app ever sees. |
| `RAZORPAY_KEY_SECRET` | secret | Server only. It signs nothing that leaves the server; it checks the checkout signature and calls the Razorpay API. |
| `RAZORPAY_WEBHOOK_SECRET` | 16+ characters | Must equal the secret typed in the Razorpay dashboard webhook. |
| `RAZORPAY_GURU_PLAN_ID` | `plan_…` | The Razorpay plan for Guru: period **monthly**, interval **1**, amount **19900**, currency **INR**. The server refuses a plan that does not match the catalogue. `RAZORPAY_GURU_TEST_PLAN_ID` is read as the older name. |
| `DHASHU_PAYMENT_BYPASS` | `1` / unset | Development only. **Refused at startup** whenever the mode is `test` or `live` (also `live_pilot`). |
| `DHASHU_TERMS_URL`, `DHASHU_PRIVACY_URL` | `https://…` | Optional. When set, Terms and Privacy links appear next to the Refund & cancellation policy link (pay screens, receipts, web footer). |
| `DHASHU_SUPPORT_EMAIL` | email | Optional. Shown on `/refund-policy` (default `hello@dhashu.com`). |
| `DHASHU_ASYNC_BILLING` | `1` / unset | "Check again" asks the worker instead of calling Razorpay in the request. |
| `DHASHU_BILLING_WEBHOOK_MAX_AGE` | seconds (default 172800) | Older signed events are refused as replays. |

**Startup refusals** (names only, never values; `billing_catalog.startup_check`):
- In **every** environment: a `rzp_live_` key in `test`, a `rzp_test_` key in `live`, or the bypass in `test`/`live`.
- In **production**: `sandbox` mode; and `test`/`live` without the key id, the key secret and a webhook secret of 16+ characters.

## Webhook to register in the Razorpay dashboard

- **URL:** `https://<your API host>/billing/webhooks/razorpay` (for example `https://api.dhashu.com/billing/webhooks/razorpay`)
- **Secret:** the same value as `RAZORPAY_WEBHOOK_SECRET`
- **Events to tick:**
  - `payment.captured`, `payment.failed`, `order.paid`
  - `refund.processed`, `refund.failed`
  - `subscription.activated`, `subscription.charged`, `subscription.pending`, `subscription.halted`, `subscription.cancelled`, `subscription.completed`

Each delivery is checked with HMAC-SHA256 over the **raw body** (constant-time compare). Events older than 48 h are refused. Each event id is stored once (`BillingEvent`), so a retried delivery is a silent success and never grants twice. Refused deliveries raise the `payment_webhook_failure` alert (codes only).

Do this in the **Test mode** dashboard now, and again in **Live mode** at the switch (each mode has its own webhooks and secrets).

## How the app pays (no card data reaches us)

1. The member taps **Pay**. `POST /api/v1/payments/orders {product, reference?, idempotency_key}`. The server takes the amount, currency and product from the catalogue and creates the Razorpay **order**, or for Guru a **subscription**, bound to the member and the exact scope. A double tap, a retry or the same key reuses the same order.
2. The app opens `https://<API host>/pay/checkout/<token>` in the **in-app browser** (Custom Tabs / SFSafariViewController). The token is signed, lasts 30 minutes and names one purchase of one member. The page runs Razorpay **Standard Checkout**: UPI, cards and netbanking, plus UPI apps, which Custom Tabs can open. Card, UPI and bank details stay inside Razorpay's frame.
3. On success the page sends `razorpay_order_id` (or `razorpay_subscription_id`), `razorpay_payment_id` and `razorpay_signature` to `/pay/verify/<token>`. The bearer app route `POST /api/v1/payments/orders/<id>/verify` does the same checks for a future in-app SDK. The server:
   - checks the signature with the **key secret** (constant time);
   - fetches the payment from Razorpay;
   - checks the order or subscription binding, the amount and the currency;
   - grants the entitlement **once**.
   An `authorized` payment shows "Confirming…" until it is captured.
4. The page returns the member to the app (`dhashu://pay/return`). The app asks the server for the state and shows Paid ✓, Waiting for your match, Failed, Cancelled or Confirming. It never decides anything from the link itself.
5. If the app was closed, the webhook confirms the payment; "Check again" reconciles once.

**CSP:** the app's own WebView CSP is **unchanged**, because checkout never runs inside the app WebView. The hosted checkout page uses the server's HTML policy (`security_headers.html_policy`), which already allows only:
- `script-src https://checkout.razorpay.com`;
- `frame-src https://api.razorpay.com https://checkout.razorpay.com`;
- `connect-src https://*.razorpay.com`.

## Two gateways: Razorpay and PayU

`payment_gateway.PaymentGateway` is the one interface (`create_order`, `build_checkout`, `verify`, `refund`, `status`). `pay_service` never names a gateway. The gateway for **new one-time payments** is `DHASHU_PAYMENT_PROVIDER` (`razorpay` by default), overridden live in **Admin › Payments › Gateways & switches**. **Guru always stays on Razorpay.** A payment keeps the gateway it was opened with: an order under 30 minutes old is finished there, and its refunds go there too. If one step is ever paid twice, both payments are kept, the second is flagged and a `duplicate_payment` alert is raised, so it can be refunded.

| Setting | Where | Notes |
|---|---|---|
| `DHASHU_PAYMENT_PROVIDER` | web, worker, admin | `razorpay` or `payu`. The admin choice wins. |
| `PAYU_MERCHANT_KEY`, `PAYU_MERCHANT_SALT` | web, worker, admin | Live values, **server only**. Used only in `live`. |
| `PAYU_TEST_MERCHANT_KEY`, `PAYU_TEST_MERCHANT_SALT` | web, worker, admin | Used in `test` and `sandbox`. The live key is refused there. |
| `PAYU_MERCHANT_ID`, `PAYU_CLIENT_ID`, `PAYU_CLIENT_SECRET` | optional | Kept for PayU APIs that need them. Checkout does not use them. |
| `DHASHU_GATEWAY_ENCRYPTION_KEY` | web, worker, admin (same value) | Needed to save gateway keys from the admin. A saved key wins over the variable and is never shown again. |
| `DHASHU_PAY_PUBLIC_ORIGIN` | admin | The API's https origin, for payment links. |

PayU checkout: the app opens the same `/pay/checkout/<token>` page in the in-app browser. The server signs the form (SHA-512) and the page posts it to PayU. PayU posts the browser back to `/pay/payu/return/<token>`; the reverse hash is checked and then PayU's `verify_payment` API is asked. **Only that answer grants anything**, after the amount, currency and transaction id match. PayU runs in `test`, `sandbox` and `live`; `live_pilot` is Razorpay only.

PayU webhook: `POST https://<API host>/api/v1/payments/payu/webhook`, for successful, failed, refund and dispute events. Payment events need a valid reverse hash and are then confirmed with the API. PayU does not sign refund and dispute events, so they grant and change nothing by themselves: a refund event makes the server ask PayU for the refund's real state, and a dispute raises a `payment_dispute` alert. Repeated deliveries do nothing. Every delivery is listed in **Admin › Payments › Webhook log** (180 days, no personal data, no payload).

Late-cancellation fees are payable on both gateways: Settings › Payments shows "To pay" (`late_cancellation`).

## Testing with Razorpay test mode (no real money)

Use the Razorpay **Test mode** keys and dashboard. Test payment details (from Razorpay's documentation; check the current list there):
- **Card success:** `4111 1111 1111 1111` (Visa) or `5267 3181 8797 5449` (Mastercard), any future expiry, any CVV, OTP `1234` if asked.
- **Card failure:** use the dashboard's failure option on the test bank page.
- **UPI success:** `success@razorpay`. **UPI failure:** `failure@razorpay`.
- **Netbanking:** pick any bank, then Success or Failure on the test page.

Walk-through:
1. Verification ₹1,999 → Paid ✓.
2. Date mechanics: member A pays → "Waiting for your match". Member B pays → date planning opens.
3. Guru: subscribe, then cancel in Settings › Payments.
4. Check the event list in the dashboard.
5. Refund one payment from Admin › Payments and check that the step locks again.

## Switching to live (no code change)

1. In the Razorpay **Live** dashboard:
   - activate the account and complete KYC;
   - create the Guru plan (monthly, ₹199);
   - add the webhook (same URL and events, a **new** secret).
2. In Railway (web, worker and admin services):
   - `DHASHU_BILLING_MODE=live`;
   - `RAZORPAY_KEY_ID=rzp_live_…`;
   - `RAZORPAY_KEY_SECRET`;
   - `RAZORPAY_WEBHOOK_SECRET` (the live one);
   - `RAZORPAY_GURU_PLAN_ID` (the live plan).
   Make sure `DHASHU_PAYMENT_BYPASS` is not set.
3. Deploy. The web process refuses to start if any value is missing or a test key is left in. Members then see no "Test payment" label.
4. Test entitlements do **not** carry over: each purchase and entitlement stores its mode, and only the current mode's entitlements open gates.

## Admin

- **Admin › Payments** (owner only, audited):
  - list and filter payments by status, product and mode, with opaque member ids;
  - refund in full or in part, with a reason; after a full refund the entitlement is removed and the step locks again;
  - open a payment's timeline, ask the gateway for its current state, and create or withdraw a payment link for a member;
  - read the webhook log; switch gateway, switch background checks, save keys and test a connection (the switches and keys need a fresh authenticator code);
  - view the Guru subscription state.
- **Admin › Verification resets** (owner only, audited): "Reset this step" for verification stuck as outcome unknown or stalled. Check with the provider first.
- **CLI:** `python billing_admin.py status|reconcile|refund --purchase-id …` (refund needs `--apply`).

## One price list (prd-pricing)

- `billing_catalog.py` is the **only** place a price is written: `PRODUCTS`, `LATE_CANCELLATION` (the late-cancellation penalty) and `SANDBOX_TEST_AMOUNT` (the older sandbox/pilot ₹1, never used in `test` or `live`).
- `payments.py` keeps only the historical purpose names and labels; `payments.fee()` reads each amount from the catalogue.
- `test_one_price_list.py` fails if a second price table, or a catalogue amount written as a literal, appears in product code. It also checks that `test` and `live` charge the full catalogue price.

## Store billing for Guru (owner decision "Option A", not built yet)

**Decision:** Razorpay stays for **verification, date, relationship and engagement** (real-world services). For the **Guru digital subscription**:
- **Android** will offer Razorpay **alongside Google Play Billing** (India user choice billing);
- **iPhone** will use **Apple in-app purchase** for Guru only.
Play Billing and StoreKit are **not built now**.

### What is ready on the server

- **One Guru entitlement, whichever store sold it.** `BillingPurchase.provider` records the seller: `razorpay` today, and `google_play` or `app_store` later (`billing_catalog.GURU_PROVIDERS`). `pay_service.guru_access` reads captured, unrefunded Guru purchases from **any** of those providers and applies the same active, grace and locked rules. The Guru gate (`require_guru`) does not care who sold the subscription.
- A store-sold subscription is cancelled in its store. `POST /payments/guru/cancel` answers `store_subscription` with a plain message.

### Products to create

| Store | Product | Settings |
|---|---|---|
| Google Play Console | Subscription `guru_monthly`, one base plan `monthly-autorenew` | INR 199/month (or the price the client decides), auto-renewing, grace period 3 days (matches our rule), account hold off or short |
| Google Play Console | Enable **User Choice Billing** for India | So Razorpay appears as the alternative; Google's reduced service fee applies to UCB transactions |
| App Store Connect | Auto-renewable subscription group "Guru", product `com.dhashu.app.guru.monthly` | Tier nearest ₹199; billing grace period on (3 days) |

### Server-side verification (to build with the store integration)

1. **App → server:** the app sends the store purchase token (Play) or the signed transaction (App Store) to a new `POST /api/v1/payments/store/guru`.
2. **Google Play:** verify with the Google Play Developer API (`purchases.subscriptionsv2.get`) using a service account kept in a server setting. Check the package name, product id, `acknowledgementState` and expiry, then acknowledge the purchase.
3. **Apple:** verify the JWS transaction with the App Store Server API (or the App Store Server Library), checking the bundle id, product id and expiry.
4. **Record:** a `BillingPurchase` with `provider` = `google_play` or `app_store`, `provider_id` = the purchase token or original transaction id (unique), `paid_until` = the store expiry, and `amount` = the catalogue price, for reporting. The same `guru_access` then applies.

### Store notifications

- **Google:** Real-time developer notifications (Pub/Sub push to a new signed endpoint) for renewal, grace, hold, cancel, revoke and refund. Each updates `paid_until` and `subscription_status`, idempotent per message id, like the Razorpay webhook.
- **Apple:** App Store Server Notifications V2 (signed JWS) for DID_RENEW, DID_FAIL_TO_RENEW (grace), EXPIRED, REFUND and REVOKE.

### Client decisions needed

1. **Android first, or both stores together?** Android first is smaller: user choice billing keeps Razorpay as an option.
2. **Store fee on Guru:** Google and Apple keep a share of each store payment (reduced under user choice billing and small-business programmes). Should DhaShu absorb it, or price Guru higher in the stores?
3. **Same price on all platforms?** ₹199 everywhere is simplest for members. The stores' price tiers may not land exactly on ₹199.
