# Signzy production test on Dream-Sim

This switch applies to the entire Railway simulation service. Arrange a quiet testing window with just the two consenting testers. Real identity data goes to Signzy and requests may be billable. Keep unrelated users out of this window. Record the original settings before changing them.

## Prepare

1. Build Android and iOS in Codemagic from the updated master and install the builds on the test phones. Keep the app pointed at Dream-Sim. Earlier builds reject the production camera host.
2. Use two fresh accounts. Keep earlier records intact. Test approvals, document sessions, face results and background checks cannot substitute for live evidence.
3. Confirm the production account is enabled for DigiLocker 2.0, Liveness Secure with face matching, Individual Court Case and FIR search and result. Creating a DigiLocker link only checks the first operation.
4. Check that verification is on in Admin, with court and FIR enabled. Existing payment requirements, final approval rules, employment settings and the simulation clock stay as configured. Let any in-flight checks finish before switching.

## Switch together

In Railway, select the simulation environment. Stage the following on **both Dream-Sim and bgv-worker**. Keep existing shared references intact.

| Variable | Production test | Return to sandbox |
| --- | --- | --- |
| SIGNZY_ENV | production | preproduction |
| SIGNZY_PRODUCTION_ENABLED | 1 | 0 |
| DHASHU_AGREEMENT_SIGNZY_LIVE | 1 | restore original value or unset |

Set SIGNZY_ENV to the same value on dhashu-admin for consistent reporting. Keep the production key on the API and worker only. No mobile key is needed. Leave the receipt encryption key and the DigiLocker callback and return URLs unchanged. Keep DHASHU_DIGILOCKER_ENABLED, DHASHU_BGV_POLICY_ENABLED, DHASHU_BGV_APP_ENABLED, DHASHU_FACE_MATCH_ENABLED, DHASHU_LIVENESS_SECURE_ENABLED and DHASHU_IDENTITY_CAPTURE_ENABLED at 1 on the API and worker.

Deploy the staged settings and wait for all services to succeed before opening the verification screen. Check /api/v1/health and /api/v1/ready. Those endpoints indicate service health only.

## Test on both devices

1. Complete signup and the normal verification payment if required. Share Aadhaar via DigiLocker. Check that the app returns to Verification and retrieves the correct document.
2. Give live selfie consent. Check that the camera opens, returns to Verification and reports a successful liveness and face match. The expected production camera host is liveliness.signzy.app. Confirm the host on the first real session. If the vendor supplies another hostname, stop and confirm it with Signzy. Keep the full camera link and tokens private.
3. Check the production court and FIR results for both accounts in Admin. Complete any required approval. A redirect alone cannot approve a user.
4. As the pair reaches each agreement, check that date, relationship entry and Guru contact sharing each require their own live check and return to the correct agreement. Verify completion independently for each member.

| Return path on Dream-Sim | Expected app destination |
| --- | --- |
| /public/digilocker/return | dhashu://verify/digilocker |
| /public/signzy/liveness/return/{nonce} | dhashu://verify/face |
| /public/signzy/agreement/return/{nonce} | dhashu://agreement/face |

The separate POST callback at /public/signzy/digilocker/callback/{nonce} acknowledges delivery only. Test automatic return and the manual fallback on real devices.

## Restore

Wait for any outstanding production results before switching back. Restore the settings together and redeploy. Resume with sandbox accounts. Preserve live records for authorized review subject to normal retention. Never copy an approval between environments.
