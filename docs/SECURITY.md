# Security settings and protections

The rules the server enforces, the settings that tune them from Railway, and where each lives. Alerts are in `docs/ALERTS.md`; payments in `docs/PAYMENTS.md`.

## Rate limits

All counters are atomic rows in the shared `AuthThrottle` table (`auth_sessions.throttle`: one upsert per key, no table locks), so they hold across every worker and thread. Keys are HMACs, so no phone number, IP or member id is stored. Every refusal is a **429** with the real **Retry-After** and the catalogue code `rate_limited` (or `login_locked`). The app shows the wait in plain words.

Measured added latency of one check on local PostgreSQL 16: **p50 0.9 ms, p95 2.2 ms**.

### Central per-route budgets (`rate_budgets.py`)

Signed-in requests are keyed on the member; signed-out requests on the trusted client IP.

| Group | Routes | Signed in (member) | Signed out (IP) | Setting |
|---|---|---|---|---|
| `payments_write` | `POST /api/v1/payments/*` | 30 / 10 min | none | `DHASHU_RATE_PAYMENTS_WRITE` |
| `pay_page` | `/pay/*` (hosted checkout) | none | 60 / 10 min | `DHASHU_RATE_PAY_PAGE` |
| `uploads` | selfie, identity capture | 20 / hour | none | `DHASHU_RATE_UPLOADS` |
| `guru` | Guru messages and actions | 60 / 10 min | none | `DHASHU_RATE_GURU` |
| `report` | Report a problem | 10 / hour | none | `DHASHU_RATE_REPORT` |
| `invites` | invite check and redeem | 20 / hour | 20 / hour | `DHASHU_RATE_INVITES` |
| `search` | REACH and discovery reads | 120 / min | none | `DHASHU_RATE_SEARCH` |
| `member_default` | every other `/api/v1` request | 600 / min | 300 / min | `DHASHU_RATE_MEMBER_DEFAULT` |

- Format: `count/seconds`, for example `DHASHU_RATE_GURU=60/600`. An invalid value falls back to the default.
- `DHASHU_RATE_BUDGETS=0` switches this layer off. Use it for development only.

### Route-specific limits (in their own modules)

| What | Key | Budget | Where |
|---|---|---|---|
| OTP send | IP | 20 / 10 min; 200 / day | `auth.start_challenge` |
| OTP send | number | 1 / min, then 3 / 10 min, then 4 / hour (a growing back-off); daily cap `DHASHU_OTP_PER_NUMBER_DAY` (5) | `auth.SEND_BUDGETS`, `otp_policy` |
| OTP send | device | 10 / hour | `auth.SEND_DEVICE_HOUR` |
| OTP send | everyone | `DHASHU_OTP_GLOBAL_PER_HOUR` (300), the breaker | `otp_policy` |
| OTP verify | IP | 30 / 10 min | `auth.verify_challenge` |
| OTP verify | device | 30 / 10 min | `auth.CHECK_DEVICE` |
| OTP verify | number | 10 wrong guesses / day, across all codes; 5 per code | `auth.CHECK_CONTACT_DAY` |
| Password sign-in | IP and number | 10 / 15 min | `member_password.login` |
| Password sign-in | number | **locked 15 min after 5 failures** (same answer whether or not an account exists) | `member_password.LOCK_*` |
| Payments (per member) | create / verify / outcome / refresh / Guru cancel | 10 / 20 / 30 / 30 / 5 per 10 min | `pay_api.LIMITS` |
| Member writes (all routes) | member | `DHASHU_RATE_USER_WRITES` (60 / min per route group) | `abuse_guard` |
| Admin sign-in | email and IP | 10 / 15 min | `admin_dashboard/security.py` |

### Not rate-limited on purpose

- **The Razorpay webhook.** It is checked by signature first, then made idempotent per event id. A budget would let an outsider starve real Razorpay deliveries, so only signature failures are counted (`payment_guard`) and alerted.
- **The admin service.** It has its own sign-in limits, TOTP, short sessions and an audit row for every action.

**Trusted client IP:** set `DHASHU_TRUSTED_PROXY=railway` (or `cloudflare`) on Railway. Without it, the IP cannot be resolved behind the proxy, and the signed-out key falls back to request headers a client controls.

## Sign-in

- **OTP codes:** expire after 10 minutes and work once; redemption is atomic. Responses are identical and padded to 600 ms for known and unknown numbers. India only (`DHASHU_OTP_COUNTRIES`).
- **Passwords:**
  - 12–128 characters; common or guessable passwords are refused (`password_policy.py`: a built-in list, common words padded with digits or symbols, straight runs, repeated characters, the member's own phone digits);
  - hashed with **scrypt**; an older hash is upgraded on the next good sign-in;
  - setting or resetting a password needs a fresh OTP and revokes every session.
- **Sessions:**
  - mobile access token 15 min, rotating refresh token 7 days (reuse revokes every session), absolute 30 days;
  - revoked on sign-out-all, a password change, a member lock and account deletion;
  - **bound to the phone** that started them (`X-DhaShu-Device`, a random install id): a refresh from another phone is refused;
  - a **new phone** signing in is noted for the member in Settings › Security.
- **Credential stuffing:** many networks trying one number, or one network trying many numbers, raises `credential_stuffing`. Only hashes are stored.

## Headers and transport

- **HSTS** on HTTPS: `DHASHU_HSTS_SECONDS`.
- **CSP:**
  - **enforced by default** on HTML pages (`DHASHU_CSP_MODE=enforce`; `report-only` or `off` to opt out);
  - scripts need the per-request nonce, and only Razorpay checkout is allowed as an outside host;
  - `DHASHU_CSP_REPORT_URI` (optional, https) adds `report-uri`;
  - API answers use `default-src 'none'; frame-ancestors 'none'`.
- `X-Frame-Options: DENY`, `nosniff`, a strict referrer policy and `Cache-Control: no-store` on member data.
- The hosted checkout page sends `Referrer-Policy: no-referrer`, so its token never leaks.

## Secrets and logs

- **Startup:** secrets come from the environment only. Startup refuses a weak or missing `SECRET_KEY`, unsafe billing keys (`billing_catalog.startup_check`) and the production test switches (`prod_guard`).
- **Log masking (every logger):** emails, phone numbers, bearer tokens, one-time codes, 40+ character hex signatures and digests, provider keys, secret-looking `key=value` fields, Aadhaar-shaped numbers and Luhn-valid card numbers (`observability.mask`).
- **Sentry:** gets codes only, and its `before_send` drops the body, cookies, user and sensitive headers.

## The app

- **Bundle:** no secrets (`test_security_hardening.py` scans `src`, `dist` and the Android assets). Release builds drop `console.*` and `debugger`.
- **WebView CSP:** allows only our API origin. Payments and DigiLocker run in the in-app browser.
- **Deep links:** a fixed list only (`ui/deepLinks.js`).
- **Certificate pinning:** ready but off (`docs/CERT_PINNING.md`).
