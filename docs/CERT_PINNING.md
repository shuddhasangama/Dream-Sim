# Certificate pinning (mobile app)

Status: **built, OFF by default.** Nothing changes until `VITE_PINNED_SPKI` is set for a build.

Code: `mobile/certPinning.js` (rules and generators), run by `mobile/vite.config.js` on every
`vite build`. Tests: `mobile/tests/appLock.test.js` (pinning section).

## What is pinned

- Only the **API host**, taken from `VITE_API_BASE_URL` (no subdomains, no other hosts).
- Pins are **SPKI SHA-256 hashes** (base64, the `pin-sha256` format), not whole certificates,
  so a renewed certificate with the same key keeps working.

## Settings (build time, Codemagic environment)

| Variable | Meaning |
|---|---|
| `VITE_PINNED_SPKI` | Comma-separated pins. **Empty = pinning off.** When set, at least **two** pins are required (the live key plus at least one backup). |
| `VITE_CERT_PINNING` | `1` = pinning is explicitly required. A **release** build then refuses to build with an empty or single-pin list. |
| `VITE_PINNED_SPKI_EXPIRES` | Optional `YYYY-MM-DD`. After this date Android stops enforcing the pins (a safety net if the app is not updated in time). |

Rules the build enforces (it fails loudly, never silently drops pins):

1. One pin alone is always refused, because a key change would lock every member out.
2. A pin must be base64 of exactly 32 bytes; duplicates are refused.
3. Pinning needs `VITE_API_BASE_URL`.
4. Release + `VITE_CERT_PINNING=1` + fewer than two pins = build error.

## How to get the pins

For the live key (run against the API host):

```sh
openssl s_client -connect API_HOST:443 -servername API_HOST </dev/null 2>/dev/null \
  | openssl x509 -pubkey -noout \
  | openssl pkey -pubin -outform der \
  | openssl dgst -sha256 -binary | openssl enc -base64
```

For a **backup** key: generate a second key pair now and keep it offline, then pin its hash:

```sh
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out backup-key.pem
openssl pkey -in backup-key.pem -pubout -outform der | openssl dgst -sha256 -binary | openssl enc -base64
```

Keep `backup-key.pem` in the company secret store, **never in this repository**. A pin of the
issuing CA's intermediate key is also an acceptable backup. Railway's TLS terminates at its
edge: confirm which key it serves (and how often it rotates) before switching pinning on.

## What the build changes

- **Android** (pinning on): writes `android/app/src/main/res/xml/network_security_config.xml`
  with a `<pin-set>` for the API host and adds `android:networkSecurityConfig` to
  `AndroidManifest.xml`. Cleartext stays off. With pinning off, the build removes exactly
  what it added, so the default project is unchanged. `CapacitorHttp` uses the platform HTTP
  stack, which enforces this config.
- **iOS**: this repository has no `ios/` project yet. When one is added, put the same pins in
  `Info.plist` under `NSAppTransportSecurity > NSPinnedDomains > API_HOST >
  NSPinnedLeafIdentities` (`SPKI-SHA256-BASE64` entries); `iosPinnedDomains()` in
  `certPinning.js` produces that exact structure.

## Rotating keys

1. Ship a build that pins **both** the current key and the next key.
2. Wait until most members have updated.
3. Switch the server to the next key.
4. Ship a build that pins the next key plus a new backup.

## Turning it on

1. Set `VITE_PINNED_SPKI` (two or more pins) and `VITE_CERT_PINNING=1` in Codemagic for
   release workflows only.
2. Build and test against the real API host. A wrong pin shows as "Connection unavailable"
   on every request.
