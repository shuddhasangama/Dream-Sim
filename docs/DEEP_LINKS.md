# Deep links (mobile app)

The app opens `dhashu://` links. Only the destinations below are accepted; any other link is ignored.
Member screens still need sign-in. A link that arrives while signed out is kept **in memory only** and opens right after sign-in. Nothing about the link is written to the device.

| Link | Opens |
|---|---|
| `dhashu://` or `dhashu://home` | Home |
| `dhashu://reach` | REACH |
| `dhashu://week` | Week |
| `dhashu://guru` | Guru |
| `dhashu://verify` | Verification |
| `dhashu://settings` | Profile and settings sheet |
| `dhashu://vision`, `dhashu://stats`, `dhashu://chemistry` | Home with that ring's editor open |
| `dhashu://plan` | The current date plan (a date reminder opens it) |
| `dhashu://pay/return?purchase=<id>` | Back from the hosted Razorpay checkout: the pay screen reads the result from the server |
| `dhashu://verify/digilocker` | Back from DigiLocker (Allow or Cancel): the Verification step fetches its result once |
| `dhashu://invite/ABCDE-23456` | Sign-up with the invite code filled in. A member who is already signed in sees "You already have an account, so this invite is not needed." |

If a member is not eligible for a screen yet (for example REACH during a date cycle), they see the server's own reason, the same as when they tap the tab.

## How it is wired

- **Android:** an `intent-filter` on `MainActivity` (`android/app/src/main/AndroidManifest.xml`) with `<data android:scheme="dhashu" />`. `launchMode="singleTask"` keeps a single app instance.
- **App code:** `src/ui/deepLinks.js` parses links (`parse`) and decides what to do (`decide`). `main.js` listens for `App.addListener('appUrlOpen')` and checks `App.getLaunchUrl()` at start-up. A link that arrives during start-up waits until the saved session has been checked.
- **iOS:** Codemagic runs `mobile/scripts/configure-ios-scenes.py` after generating the native project. It registers `dhashu` in `CFBundleURLTypes` and forwards both cold and warm launches through Capacitor.
- **Browser preview (tests only):** `window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://week'}))`.

Try it on an emulator:

```
adb shell am start -W -a android.intent.action.VIEW -d "dhashu://week" com.dhashu.app
```

## Adding https App Links later (not done now)

Do this only once `api.dhashu.com` (or the chosen web domain) is live and under our control. **Do not add the domain before then:** Android would try to verify a domain that does not answer.

1. Serve `https://<domain>/.well-known/assetlinks.json` with the app's package name `com.dhashu.app` and the SHA-256 fingerprint of the **Play App Signing** key (Play Console → App integrity), plus the upload key if needed.
2. Add a second intent filter with `android:autoVerify="true"`, scheme `https`, host `<domain>` and the path prefixes to open in the app (for example `/invite/`, `/reach`, `/week`).
3. iOS: add the Associated Domains capability (`applinks:<domain>`) and serve `/.well-known/apple-app-site-association`.
4. Extend `deepLinks.parse` to accept `https://<domain>/…` with the same fixed list of destinations, and add tests.
5. Keep the web pages working for people without the app: the same URLs must still render on the website.
