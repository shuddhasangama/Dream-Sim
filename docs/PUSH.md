# Push notifications (Firebase Cloud Messaging)

Android works now. iPhone code paths are ready; APNs is a client TODO (below).

## How it fits together

| Part | Where | What |
|---|---|---|
| App | `mobile/src/push.js`, `@capacitor/push-notifications` | Asks once after sign-up (our explainer first), sends the FCM token to the server, removes it at sign-out, opens `dhashu://` links on tap, shows foreground notifications as the in-app toast |
| API | `POST /api/v1/push/devices`, `POST /api/v1/push/devices/remove`, `GET /api/v1/push/devices/status` | The caller's own phone only. No member id is accepted |
| Storage | table `PushDevice` (migration `0015_push_devices`) | id = HMAC of the token; the token is **encrypted** (Fernet) and never logged, returned or sent to Sentry |
| Sending | `push_service.py`, job kind `push_send` on the worker | FCM HTTP v1 with a short-lived OAuth token; 429/5xx retried with back-off; UNREGISTERED tokens deleted |
| Events | `push_service.notify(conn, user_id, event)` | Respects Settings › Notifications. The lock-screen text never has names, places or private details |

Events, their notification choice and link:

| Event | Choice | Lock-screen text | Opens |
|---|---|---|---|
| new_match / mutual_interest | matches | "You have a new match on DhaShu." / "You and a match both said yes." | Week |
| partner_paid_date / _relationship / _engagement | partner | "Your match/partner has paid their share…" | Week / Home |
| date_confirmed / date_changed / date_cancelled | dates | "Your date is confirmed." … | Date plan / Week |
| verification_done / verification_attention | verification | "Your verification is complete." … | Verification |
| guru_renewal_soon / guru_renewal_failed | guru_billing | "Your Guru subscription renews in 2 days." … | Guru |
| partner_exit | partner | "There is an update about your match." | Home |

## Settings

| Setting | Where | Value |
|---|---|---|
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Railway: Dream-Sim (and bgv-worker, linked) | The whole service-account JSON (raw or base64). Missing or invalid: push stays off quietly, and the startup log says so |
| `DHASHU_DATA_ENCRYPTION_KEY` | Railway: Dream-Sim + bgv-worker | Fernet key for the stored tokens. If unset, `SIGNZY_RECEIPT_ENCRYPTION_KEY` is used. If neither is set, push is off |
| `DHASHU_PUSH_SEND_TIMEOUT` | optional | Seconds per FCM call (default 10) |
| `GOOGLE_SERVICES_JSON` | Codemagic, secure variable | base64 of `google-services.json` (see below) |

## google-services.json (never in git)

- **Local builds:** copy `google-services.json` from the Firebase console to `mobile/android/app/google-services.json`. It is in `.gitignore`, and gitleaks stays green.
- **Codemagic:**
  1. Add a secure environment variable `GOOGLE_SERVICES_JSON` with the base64 of the file (PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("google-services.json"))`).
  2. The build writes it before Gradle runs:

```sh
echo "$GOOGLE_SERVICES_JSON" | base64 --decode > mobile/android/app/google-services.json
```

Without the file the APK still builds, with push simply unavailable on that build: the Google Services Gradle plugin is applied only when the file exists.

## Test on a real phone (owner)

1. Install the new debug APK, sign in, finish sign-up, and allow notifications when asked.
2. In the admin console, open Provider status › Firebase. "Send test push to my phone" sends "This is a test notification from DhaShu." to the owner's own device only (audited).
3. Lock the phone and trigger a real event in test mode (e.g. a weekly match). The lock screen shows the plain sentence with no name or place. Tapping it opens Week.
4. Settings › Notifications › turn "Matches" off: no match pushes arrive. Turn it back on.
5. Android Settings › Apps › DhaShu › Notifications off: the app's Settings says "Push is off in your phone settings", with Open settings.

## iPhone (client TODO)

The app code already handles iOS (platform `ios`, APNs payload in every message). To switch it on:

1. In the Apple Developer account: Keys › + › enable **Apple Push Notifications service (APNs)** › download the `.p8` key (note the Key ID and Team ID).
2. Firebase console › Project settings › Cloud Messaging › Apple app configuration › upload the `.p8` with the Key ID and Team ID.
3. Register the iOS app (`com.dhashu.app`) in Firebase, add `GoogleService-Info.plist` to `mobile/ios/App/App/` (keep it out of git like the Android file), and enable the **Push Notifications** and **Background Modes › Remote notifications** capabilities in Xcode.
4. Build and test as above.
