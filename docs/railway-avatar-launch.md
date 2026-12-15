# DhaShu Android release controls

## Railway rollout

In `faithful-miracle` → `production`, set the following variables on **both Dream-Sim and bgv-worker**. Keep existing provider keys, encryption keys and billing mode intact.

| Variable | Initial value | Effect |
| --- | --- | --- |
| `DHASHU_AVATAR_ENABLED` | `1` | Existing avatar service and worker are enabled. |
| `DHASHU_BGV_ENABLED` | `0` | Pause new verification requests, identity provider work, member approval and verification charges. |
| `DHASHU_PAYMENTS_ENABLED` | `0` | Pause new gateway checkouts for all products. |

1. Configure both services before releasing the code. Deploy the worker first so that it understands the new avatar consent version. Then deploy the API. Both need the same database and encryption key. The image provider key stays on the server.
2. Build the new Android bundle in Codemagic from the same revision. Install it through the Play test track. Older clients can show obsolete daily limits or unavailable actions while the server enforces the new rules.
3. With both pauses in effect, submit a test profile. Check that the account stays pending after reopening the app and that it cannot express interest or confirm a match. Existing verified accounts retain access. Confirm a verification order and an unrelated new checkout are both refused.
4. Check avatar setup and Settings with the cases below. Check worker health and any previously pending payment callbacks. Pausing new checkouts leaves existing transactions, external links, subscriptions and reconciliation to their original gateway.
5. Turn on each service only after the corresponding live provider work and end-to-end tests. Set the relevant switch to `1` on both services and redeploy. Return it to `0` to pause new work. An in-flight provider call can finish.

## Switch behavior and handoff

The two new controls are in `launch_controls.py`. Only `1` permits the underlying configuration. Missing variables preserve existing behavior. Explicit values other than `1` pause the corresponding feature. Scriptonet can migrate the controls to Admin here, keeping the same decision for web and worker.

The BGV pause covers DigiLocker, face checks, background screening and signup approval. A pending profile still needs the usual identity, age, face, payment and screening requirements after resumption. The pause never records a verification pass. Verification checkout needs both switches enabled. Other checkout products use the payment switch independently.

The payment switch controls initiation. The existing billing mode still determines prices, required payments and provider environment. An unpaid required fee remains outstanding. Keep development bypass settings off. Do not use a switch change as proof of payment.

This revision contains Razorpay checkout and preproduction-only DigiLocker and hosted liveness guards. PayU must be connected to the same checkout control by Scriptonet. A successful payment link alone does not validate the Android order, callback, entitlement or refund flow. Confirm the approved live Signzy configuration separately before enabling checks. Keep the existing active verification rules and already verified accounts intact.

## Avatar acceptance checks

- Setup allows one generation with two options. After selection the other option is discarded. Retaking a selfie before generation is allowed. Where live verification is required, a member who has not completed it must wait for that step to resume.
- Verified members open **Settings → Your avatar**. The next set is available 30 days after the last generation request, including the signup request. There is no lifetime cap. Starting a run uses the interval even if previews are discarded or generation fails. A failed first run still requires support review.
- Replacements use the current illustration with consent. The original selfie still expires after 30 days. Repeated regeneration may change likeness over time. Cancel or provider failure preserves the current selection.
- Saving a new choice retains exactly one encrypted previous avatar in the existing `AvatarJob.protected_selected` record. No schema migration is needed. The current avatar is the only public image. Restore swaps the two. Deleting a backup requires confirmation and preserves the active image. Neither action resets the timer.
- Test the 30-day boundary using automated fixtures. Avoid changing production dates. A live image request can incur cost.
