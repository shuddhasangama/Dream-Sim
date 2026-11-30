# Push notifications (off by default)

**Today:** Settings › Notifications stores each member's choices on the server (`GET/PUT /api/v1/settings/notifications`, table `NotificationPreference`). Nothing is sent to phones yet. The screen says so plainly: "Push notifications are not switched on in this version yet. Your choices are saved and will be used as soon as they are."

| Choice | Default |
|---|---|
| New matches | on |
| Date reminders | on |
| Messages and replies | on |
| Verification updates | on |
| News and tips | **off** (opt-in only) |

## What is needed to switch push on (needs the client)

1. **Firebase project** owned by the client, with an Android app `com.dhashu.app`. Download `google-services.json`.
2. Put `google-services.json` in `mobile/android/app/` through Codemagic's secure files, never in git.
3. Install the official plugin with an exact version: `npm install --save-exact @capacitor/push-notifications@<8.x>`, then `npx cap sync android`.
4. In `main.js`, call `enablePush({env: import.meta.env, load: () => import('@capacitor/push-notifications'), onToken})` from `src/push.js` after sign-in. `onToken` sends the device token to a new server route, which still needs to be built: a token table plus FCM sending through the HTTP v1 API with a service account.
5. Build with `VITE_PUSH_ENABLED=1` (Codemagic) and set `DHASHU_PUSH_ENABLED=1` on the server (Railway). The Settings line then reads "Push notifications are on for this phone."
6. Every sender must check the member's stored choice for that kind before sending, and never put personal details in the notification text. The lock screen shows it.

iOS also needs an APNs key in Firebase and the Push Notifications capability, once an `ios/` project exists.
