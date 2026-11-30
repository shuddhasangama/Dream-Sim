# Alerts

The code emits alert events through `alerts.emit()` (`alerts.py`). Each event is:
- one structured log line `{"alert": "<event>", ...}` on the `dhashu.alert` logger (WARNING), and
- when `SENTRY_DSN` is set, a Sentry message `alert:<event>` with the fields as tags.

Fields are counts, provider names and ids only, never personal data. Each event (per provider) fires at most once per `DHASHU_ALERT_COOLDOWN_SECONDS` (300 s) per process.

| Event | Emitted when | Fields | Respond by |
|---|---|---|---|
| `server_error_spike` | ≥ `DHASHU_ALERT_5XX_PER_MINUTE` (20) responses with 5xx in 60 s, in one process | `count_last_minute` | Open Sentry issues and the Railway logs (search the `request_id`). Roll back if it started with a deploy. |
| `circuit_open` | A provider breaker opened after 5 consecutive outage failures | `provider` (`msg91`, `twilio`, `signzy`, `openai`, `openai-images`, `razorpay`, `digilocker-files`) | Check the provider's status page. The app is already failing fast and degrading gracefully. |
| `otp_provider_down` | The breaker for the SMS provider opened (`msg91`, the primary; `twilio` only if configured as the fallback). **Members can't get sign-in, sign-up or resend codes.** | `provider` | MSG91 dashboard: account balance/credit, SMS service enabled, the OTP template still DLT-approved, the auth key valid and not IP-restricted against Railway; MSG91 status page. Only if Twilio was set up as the optional fallback: set `DHASHU_SMS_PROVIDER=twilio` and redeploy. |
| `stuck_verification_jobs` | BGV requests or provider jobs have been running longer than `DHASHU_ALERT_STUCK_MINUTES` (15). Checked by the worker every 5 minutes. | `count`, `minutes` | Check that the bgv-worker service is running, and look in its logs for `dead-lettered`. |
| `payment_webhook_failure` | The Razorpay webhook refused or failed a delivery (`billing_api.billing_webhook`): bad signature, stale event, purchase not ready, billing disabled, invalid event, too large, or an internal error. An already-applied (duplicate) event is a silent 200 and never alerts. | `reason`, `status`, `error` (exception type, internal errors only) | Check Razorpay webhook deliveries and `RAZORPAY_WEBHOOK_SECRET`. |
| `abuse_spike` | Request-abuse protection saw a burst of rejected requests (c-api-abuse) | `count`, `kind` | Check the source in Cloudflare and tighten rate limits. |
| `payment_abuse` | One member crossed a payment budget (`payment_guard.py`): failed payments (5/h), bad checkout signatures (3/h), a payment that did not match its order (1/day), unpaid orders (10/day); or webhook signature failures system-wide (20/h). Owner counter: Admin › Payments. | `kind`, `count` (codes only) | Look at Admin › Payments (last 24 h). A signature or amount mismatch is an attack signal: check the member's purchases and lock the account if needed. Many failed payments: check Razorpay's status page. |
| `credential_stuffing` | Many networks tried one phone number's password (5 in an hour), or one network tried many numbers (10 in 10 minutes) (`member_password.py`). | `pattern`, `count` | Check Cloudflare for the source, tighten `DHASHU_RATE_*` if needed. Members are already slowed by the 15-minute lock after 5 failures. |
| `security_event` | A member security event: refresh-token reuse (all sessions revoked), a refresh from the wrong phone, a new phone signing in, a password change. | `kind` | Reuse or wrong-phone events in a burst mean stolen tokens: check the member and sign them out everywhere. |
| `otp_global_breaker` | OTP sends crossed the global hourly breaker (`DHASHU_OTP_GLOBAL_PER_HOUR`, default 300). | `count` | SMS pumping or a bot: check Cloudflare and MSG91 usage. |

## Manual step: Sentry alert rules (after the DSN is set)

Sentry → **Alerts** → **Create Alert** → **Issues**:

1. **Errors:** "A new issue is created" OR "The issue is seen more than **10** times in **5 minutes**". Environment `production` → notify **#dhashu-alerts** (Slack integration) and email the owner.
2. **Alert events:** "An event's **message** contains `alert:`" → notify **#dhashu-alerts**. Add a second rule for `alert:otp_provider_down` with **Urgent** priority (it blocks sign-in).
3. **Regression:** "The issue changes state from resolved to unresolved" → notify **#dhashu-alerts**.
4. **Security (security batch):** "An event's **message** contains `alert:payment_abuse`" → **High**; `alert:credential_stuffing` → **High**; `alert:otp_global_breaker` → **Urgent**; `alert:payment_webhook_failure` seen more than **5** times in **10 minutes** → **High**; `alert:security_event` more than **10** times in **10 minutes** → **High**.
5. **Login lockouts:** "An event's **message** contains `alert:credential_stuffing`" OR the log line `rate_limited` with `group=` more than **50** in **10 minutes** → **Medium** (a bot or a misconfigured proxy).
6. **5xx spike:** `alert:server_error_spike` → **Urgent**.
7. Performance (optional, needs `SENTRY_TRACES_SAMPLE_RATE` > 0): "p95(transaction.duration) > **500 ms** for 10 minutes".

**Slack:** Sentry → Settings → Integrations → **Slack** → Add Workspace, then choose the channel in each rule above.
