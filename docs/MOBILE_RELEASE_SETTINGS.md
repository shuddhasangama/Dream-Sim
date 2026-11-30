# Mobile app: release settings (UI/UX and end-to-end batches)

All are optional. Every default is safe: the feature is off or falls back quietly.

## Server (Railway, API service)

| Setting | Default | What it does |
|---|---|---|
| `DHASHU_MIN_APP_VERSION` | unset (off) | App versions older than this (for example `1.1.0`) see a full-screen **Update DhaShu** page with an **Update now** button. Use dotted numbers only; anything else is ignored. Served at `GET /api/v1/catalog/app-config` (public, ETag-cached, `max-age=300`), so allow up to about 5 minutes after a change. |
| `DHASHU_LATEST_APP_VERSION` | unset | Published only, for a future gentle "update available" hint. Nothing uses it yet. |
| `DHASHU_STORE_URL_ANDROID` | Play Store page for `com.dhashu.app` | Where **Update now** goes on Android. Must be https. |
| `DHASHU_STORE_URL_IOS` | unset | Where **Update now** goes on iPhone, once the App Store listing exists. |
| `DHASHU_PRIVACY_URL`, `DHASHU_TERMS_URL` | unset | Linked from Settings › Privacy. Until they are set, the app says the policy will be linked there and gives the support address. **Needs the client's published policy and terms.** |
| `AUTH_PUBLIC_ORIGIN` | (already set) | When it is an https origin, Settings › About links to `<origin>/delete-account` (the existing public page). |
| `DHASHU_PUSH_ENABLED` | off | Reported to the app as `push_enabled`. Turn on only when push sending exists (docs/PUSH_NOTIFICATIONS.md). |

Database: run the Alembic upgrade to **`0011_member_support`** before deploying. It adds the tables `NotificationPreference` and `ProblemReport`.

## Build (Codemagic)

| Setting | Default | What it does |
|---|---|---|
| `PROJECT_BUILD_NUMBER` (Codemagic built-in) | `dev` locally | Shown in Settings › About as the build number. It is the same value Codemagic already passes to Gradle as Android `versionCode` (`-PbuildNumber`), so nothing needs setting. |
| `package.json` `version` | `1.0.0` | Shown as the version, and compared with `DHASHU_MIN_APP_VERSION`. Keep it equal to Android `versionName` in `android/app/build.gradle`; a unit test checks they match. |
| `VITE_PUSH_ENABLED` | unset (off) | Turns on the push hook once Firebase is set up (docs/PUSH_NOTIFICATIONS.md). |

## Owner dashboard

**Problem reports** (owner only, every view audited): messages members send from Settings › Help › Report a problem. Each report shows its category, the message, the app version and an opaque member id, never a phone number or email. Each member can send at most 5 reports a day, and each device at most 20 attempts an hour.
