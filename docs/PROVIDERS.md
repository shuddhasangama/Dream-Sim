# Outside providers: what each does, how to check it, what to do when it fails

**First check for every provider:** Admin → **Provider status** → *Check now*. It runs one safe check, never shows a key, and names the setting to fix. It allows 5 checks per 10 minutes, and each run is audited.

| Provider | What DhaShu uses it for | Settings (see ENVIRONMENT.md) |
|---|---|---|
| **Razorpay** | Payments: verification Rs 1,999, dates, relationship, engagement and marriage fees, the Guru subscription (Rs 199/month) | `DHASHU_BILLING_MODE`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_GURU_PLAN_ID` |
| **Signzy** | DigiLocker identity (Aadhaar + PAN), live face check, face match, employment, criminal court and FIR checks | `SIGNZY_*` |
| **MSG91** | SMS sign-in codes | `MSG91_AUTH_KEY`, `MSG91_TEMPLATE_ID` |
| **OpenAI** | Two uses only: Guru replies and AI avatar images | `OPENAI_API_KEY`, `DHASHU_GURU_*`, `DHASHU_AVATAR_MODEL` |
| **Firebase** | Push notifications (Android first) | `FIREBASE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SERVICES_JSON` (Codemagic) |
| **Sentry** | Error reports from web, worker and admin (scrubbed) | `SENTRY_DSN` |

## When one fails

**Razorpay**
- *Keys rejected:* check the mode matches the keys (test keys for `test`, live keys for `live`).
- *"Subscriptions is off":* ask Razorpay to enable Subscriptions. Until then, Guru shows "opening soon".
- *Payments stuck on "Confirming":* Admin → Payments shows "Webhook last received". If it says never, add the webhook in the Razorpay dashboard (`/billing/webhooks/razorpay`, with the webhook secret).
- Details: [PAYMENTS.md](PAYMENTS.md).

**Signzy**
- *A pause in Admin → Signzy pauses:* the guard paused calls after errors. Read the error code, fix the cause (often credentials or a Signzy outage), and the pause re-checks itself.
- *Never retry a paid check by hand:* an "outcome unknown" check may already have been charged. Ask Signzy for the result.
- Details: `signzy-error-recovery.md`.

**MSG91**
- *418:* the server's IP is not whitelisted in MSG91. Add the Railway outbound IP of the service that sends (web, and admin for the check).
- *Low balance warning (below 500):* top up both routes (OTP route 106, transactional route 4).
- *Template rejected:* the DLT template id or sender id changed. Copy them from MSG91.

**OpenAI**
- *401:* wrong key.
- *404:* wrong model name in `DHASHU_GURU_MODEL` / `DHASHU_AVATAR_MODEL`.
- *429:* the rate limit or credit is exhausted.
- Members never see an outage: Guru falls back to its built-in answers ("Guru is busy"), and avatars say "try again later".

**Firebase**
- *Push off:* `FIREBASE_SERVICE_ACCOUNT_JSON` is missing or invalid. The start-up log says why, and nothing breaks.
- *The test push doesn't arrive:* set `DHASHU_OWNER_MEMBER_ID`, sign in on your phone, and allow notifications.
- Details: [PUSH.md](PUSH.md).

**Sentry**
- *No events:* check `SENTRY_DSN` on each service, then press *Send Sentry test* on Provider status.
