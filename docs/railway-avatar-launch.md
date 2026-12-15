# DhaShu Android release controls

## One production rollout

1. **Wait for the latest PR checks.** Once [PR #20](https://github.com/shuddhasangama/Dream-Sim/pull/20) is green, prepare the Railway changes immediately before merging. Coordinate with anyone else deploying production so that no other deployment or restart occurs in between.
2. **Save settings without restarting the old worker.** In Railway, open `faithful-miracle` → `production` → each service → **Variables**. Use the existing BGV switch. Only `DHASHU_PAYMENTS_ENABLED` is new. Keep the existing secrets, provider modes and database. If the redundant `DHASHU_BGV_ENABLED` was added following the earlier instructions, remove it.

   | Variable | Dream-Sim | bgv-worker | dhashu-admin |
   | --- | --- | --- | --- |
   | `DHASHU_BGV_APP_ENABLED` | `0` | `0` | `0` |
   | `DHASHU_PAYMENTS_ENABLED` | `0` | `0` | `0` |
   | `DHASHU_AVATAR_ENABLED` | `1` | `1` | Leave unchanged |
   | `DHASHU_PAYMENT_BYPASS` | `0` or absent | `0` or absent | `0` or absent |

   Keep the deprecated `DHASHU_FEES_WAIVED` at `0` or absent too. Check **Details** for unrelated changes. On Windows, [hold **Alt** while clicking **Deploy**](https://docs.railway.com/deployments/staged-changes) to save without redeploying. A normal Deploy can restart the previous worker, which requires BGV to be enabled. The running release continues with the old settings until replaced.
3. **Merge once.** Merge `codex/avatar-controls` into `master`. Record the merge commit ID. Confirm that `bgv-worker`, `Dream-Sim` and `dhashu-admin` all deploy that commit. If any service needs manual deployment, deploy the latest `master` commit, starting with the worker. Avoid restarting an older deployment. No new database migration is required.
4. **Check the server.** Verify the web and admin health endpoints and worker logs. In **Admin → Provider status**, Signzy and Razorpay should show paused with **Check now** disabled. Opening this page and deploying the code do not initiate gateway or BGV availability checks while paused. Earlier payment transactions may still reconcile. Review pending callbacks separately.
5. **Build once in Codemagic.** Select `master` at the merged commit and run **DhaShu Android Play Bundle** (`android-play`). Use the existing `dhashu-upload` signing identity. Confirm the build number is greater than the last version uploaded to Play. Download the signed release `.aab`.
6. **Test against production.** Upload the bundle to the existing Google Play internal test track. Test both an upgrade and a clean install, including a phone that previously crashed at launch. Confirm a new profile can be submitted and remains pending after reopening, with interest and matching locked. Existing verified accounts keep access. Verify that new checkouts and verification requests are blocked. Use the avatar checks below.
7. **Publish the tested bundle.** After the checks pass, promote the same build to the production track for review. Monitor launch crashes, worker failures and payment callbacks. Leave the two pause switches at `0` until the respective integrations are ready.

## Owner transaction checks

**Admin → Provider status** reads up to 20 transactions per provider, pending first, from the local database every 15 seconds while the page is visible. It shows the internal transaction reference, status, initiation time and last recorded lookup or job completion. The button enables when the selected record is eligible. Selecting **Check now** queues a status lookup on the worker. It never starts a paid search, checkout or refund. Existing worker automation is independent.

- Signzy requires an existing court or FIR result linked to its original search, a readable sealed identifier, a pending state, a 60-second interval and fewer than five rechecks. Ambiguous results stay in the member review flow.
- Razorpay requires an eligible pending order, subscription or refund with a stored gateway reference. A queued or running check or a job completed within 30 seconds blocks another request. The owner check limit also applies.
- Before resuming, check `SIGNZY_ENV`, `DHASHU_BGV_APP_ENABLED`, the existing receipt encryption configuration and `DHASHU_BILLING_MODE` across the relevant services. Admin needs the same environment for the relevant records. Keep provider credentials on the server. Never paste secrets into the PR or Android app.
- After provider approval and integration testing, change only the relevant pause switch to `1` on all three services and deploy those settings. Review queued work before resuming. Set it back to `0` to pause new work. A call already in progress may finish. No new Android build is required for a switch change alone.

## Switch behavior and handoff

The existing `DHASHU_BGV_APP_ENABLED` and new `DHASHU_PAYMENTS_ENABLED` controls are in `launch_controls.py`. Only `1` permits the underlying configuration. Missing variables preserve existing behavior. Explicit values other than `1` pause the corresponding feature. Scriptonet can migrate the controls to Admin here, keeping the same decision for web and worker.

The BGV pause covers DigiLocker, face checks, background screening and signup approval. A pending profile still needs the usual identity, age, face, payment and screening requirements after resumption. The pause never records a verification pass. Verification checkout needs both switches enabled. Other checkout products use the payment switch independently.

The payment switch controls initiation. The existing billing mode still determines prices, required payments and provider environment. An unpaid required fee remains outstanding. Keep development bypass settings off. Do not use a switch change as proof of payment.

This revision contains Razorpay checkout and preproduction-only DigiLocker and hosted liveness guards. PayU must be connected to the same checkout control by Scriptonet. A successful payment link alone does not validate the Android order, callback, entitlement or refund flow. Confirm the approved live Signzy configuration separately before enabling checks. Keep the existing active verification rules and already verified accounts intact.

## Avatar acceptance checks

- Setup allows one generation with two options. After selection the other option is discarded. Retaking a selfie before generation is allowed. Where live verification is required, a member who has not completed it must wait for that step to resume.
- Verified members open **Settings → Your avatar**. The next set is available 30 days after the last generation request, including the signup request. There is no lifetime cap. Starting a run uses the interval even if previews are discarded or generation fails. A failed first run still requires support review.
- Replacements use the current illustration with consent. The original selfie still expires after 30 days. Repeated regeneration may change likeness over time. Cancel or provider failure preserves the current selection.
- Saving a new choice retains exactly one encrypted previous avatar in the existing `AvatarJob.protected_selected` record. No schema migration is needed. The current avatar is the only public image. Restore swaps the two. Deleting a backup requires confirmation and preserves the active image. Neither action resets the timer.
- Test the 30-day boundary using automated fixtures. Avoid changing production dates. A live image request can incur cost.

## Update, 15 December 2026: PayU, Admin switches and the third BGV position

- `DHASHU_BGV_APP_ENABLED` is still the only BGV switch and `0` still means paused, exactly as above. It also accepts `skip`: sign-up needs no checks, and a finished profile goes straight in as `skipped`, never `verified`. Moving back to `1` or `0` locks `skipped` members until they verify.
- The owner can set the same three positions in **Admin → Payments → Gateways & switches** (On, Paused, Off). That choice wins over the variable on all three services within seconds.
- PayU uses the same checkout control: `DHASHU_PAYMENTS_ENABLED=0` pauses new checkouts on both gateways.
- Owner transaction checks also cover PayU payments and partial refunds. They are requested from the payment's details in **Admin → Payments**.
- Replacement avatars now have a limit of five sets in all. A failed run still uses the 30 days but is not counted in the five. While a member waits, Settings offers a prefilled email to support.
- Database migration `0024_payments_admin_bgv_switch` is required for this update.
- The owner or support can release one member's 30-day wait in **Admin → Users → the member's page → Avatar**. It works once for that wait and does not change the limit of five. Database migration `0025_avatar_lock_release` is required.
