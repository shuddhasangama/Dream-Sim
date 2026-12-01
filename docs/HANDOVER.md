# DhaShu handover: start here

DhaShu is a dating app for people who want a serious relationship. Members sign up, verify, see who fits them (REACH), meet through planned dates, and move through relationship stages, with Guru as a private coach. This page is the entry point; each link goes to one focused document.

## The documents

| Topic | Read |
|---|---|
| How the system fits together (services, data flow) | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Run everything on your Windows laptop | [LOCAL_SETUP.md](LOCAL_SETUP.md) |
| Every setting, per service (generated from the code) | [ENVIRONMENT.md](ENVIRONMENT.md) |
| Ship a release (branch to APK) | [RELEASE_RUNBOOK.md](RELEASE_RUNBOOK.md), checklist in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) |
| Go live with real payments | [GO_LIVE_RUNBOOK.md](GO_LIVE_RUNBOOK.md), [PAYMENTS.md](PAYMENTS.md), [PAYMENTS_GO_LIVE.md](PAYMENTS_GO_LIVE.md) |
| Each outside provider: what it does, how to check it, what to do when it fails | [PROVIDERS.md](PROVIDERS.md) |
| Something is broken | [INCIDENTS.md](INCIDENTS.md), alerts in [ALERTS.md](ALERTS.md) |
| Backups and a tested restore | [BACKUP_RESTORE.md](BACKUP_RESTORE.md) |
| Database changes | [MIGRATIONS.md](MIGRATIONS.md) |
| Keys and rotation | [KEY_MANAGEMENT.md](KEY_MANAGEMENT.md) |
| Push notifications | [PUSH.md](PUSH.md) |
| Load and speed budget | [SCALING.md](SCALING.md) |
| Real client IP behind Cloudflare | [CLIENT_IP.md](CLIENT_IP.md) |
| App certificate pinning | [CERT_PINNING.md](CERT_PINNING.md) |
| Every route and who may call it (generated) | [ROUTE_INVENTORY.md](ROUTE_INVENTORY.md) |

## Settings per service (Railway)

The full list, with purposes and formats, is in [ENVIRONMENT.md](ENVIRONMENT.md). The ones a new owner must check first:

| Service | Must have |
|---|---|
| **Dream-Sim** (web) | `DATABASE_URL` (Railway), `SECRET_KEY`, `AUTH_PUBLIC_ORIGIN`, `MSG91_AUTH_KEY` + `MSG91_TEMPLATE_ID`, `DHASHU_BILLING_MODE` + the `RAZORPAY_*` keys for that mode, `SIGNZY_*`, `OPENAI_API_KEY` + `DHASHU_GURU_*` (if Guru AI is on), `DHASHU_DATA_ENCRYPTION_KEY`, `FIREBASE_SERVICE_ACCOUNT_JSON`, `SENTRY_DSN` |
| **bgv-worker** | The same database, Signzy, OpenAI and Firebase settings as web, plus `DHASHU_PROCESS_ROLE=worker`, `SENTRY_DSN` |
| **dhashu-admin** | `ADMIN_PUBLIC_ORIGIN`, `ADMIN_TOTP_ENCRYPTION_KEY`, `ADMIN_REPORT_DATABASE_URL`, `WAITLIST_ENCRYPTION_KEY`, `DHASHU_OWNER_MEMBER_ID`, `DHASHU_OWNER_FIRST_NAME`, `SENTRY_DSN`, plus reference variables to the provider settings that the Provider status page checks |
| **Codemagic** (app builds) | `GOOGLE_SERVICES_JSON` (base64), the signing settings in [MOBILE_RELEASE_SETTINGS.md](MOBILE_RELEASE_SETTINGS.md) |

**Never set in production** (the services refuse to start): `DEMO_MODE`, `DHASHU_LOCAL_HARNESS`, `DHASHU_SIMULATED_CLOCK`, the `*_TEST` switches.

## Daily health in 2 minutes

1. Open `/api/v1/ready` on the web service: it should say ready.
2. Admin → Overview: the launch cards show today's sign-ups, payments and problems.
3. Admin → **Provider status** → *Check now* on any provider you are unsure about (Signzy, Razorpay, MSG91, OpenAI, Firebase, Sentry).
4. Sentry: no new unresolved issues.
