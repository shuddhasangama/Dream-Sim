# User reporting and blocking — deployment guide

Prepared 5 December 2026. Branch: `codex/user-safety-release`.
Workspace: `C:\DreamContractLocalBKP\ChatGPT\dhashu-user-safety-release`.
Based on GitHub master `6f53e448`. The historical phase2 workspace is untouched.

## Included

- Report user, Report & block user, and Block without reporting after the mobile debrief, independently of mandatory green flags or saving feedback.
- Controls on revealed weekly/discovery profiles and active match/date planning screens, before a date happens.
- Reasons, optional explanation, explicit confirmation, retry-safe submission and Android back dismissal.
- Private review in the existing owner admin **Problem reports** section, including reported member, reporter, context and action. Existing assignment, internal notes and resolution remain.
- Report alone leaves the pairing active. Blocking excludes both members from each other's REACH and future matching, ends active lock-ins and closes outstanding date plans. API guards reject stale pairing actions, including after-date actions through Guru.
- Reports are not shared through debrief flags. Allegations do not automatically change BGV results or globally suspend accounts.
- Existing field-encryption settings apply to report text. Web and admin must share the existing data-encryption key when field encryption is enabled; no new key is required.

## Limits

Blocking does not contact restaurant providers or issue refunds. The owner inbox flags outstanding dates for booking/payment follow-up. Existing outcome and payment records are preserved. Handle any external booking promptly.

Reports require manual review in the owner dashboard. This release does not add email/SMS alerts, attachments or unblocking. Resolving a report does not remove its block. An in-app block cannot prevent contact outside DhaShu. This feature is not an automatic chat-moderation engine.

## 1. Publish the reviewed code

Run in PowerShell:

```powershell
cd C:\DreamContractLocalBKP\ChatGPT\dhashu-user-safety-release
git status --short
git log -1 --oneline
git push -u origin codex/user-safety-release
```

Create a pull request from **codex/user-safety-release** into **master** in Dream-Sim. Have Scriptonet review it and wait for CI, then merge. The repository release checklist calls for a reviewer other than the author. If master has moved, update the branch and rerun affected checks before merging. Do not copy the historical phase2 folder or reset users.

## 2. Deploy Railway first

Open the existing [Railway project](https://railway.com/project/c768517b-18ad-4855-8bad-521915324c10) → production.

1. Take a Postgres backup using the existing backup procedure.
2. Deploy **Dream-Sim** from the merged master commit. Verify its deployment SHA.
3. Deploy **bgv-worker**, then **dhashu-admin**, from the same commit. The Investor Room service is unrelated.
4. Keep existing database/authentication variables. No new flag is needed; `DHASHU_DAILY_DISCOVERY` does not activate this feature.
5. Schema: additive table `MemberSafetyAction`, included in both schemas and migration `0021_member_safety`. If Alembic is already adopted, retain the pre-deploy command `python -m alembic upgrade head`. Otherwise existing startup schema initialization creates the table. Do not stamp, downgrade or change migration history for this release.
6. Check `/api/v1/ready` and startup logs before distributing mobile builds.

Read-only confirmation in **Dream-Sim → Console**:

```bash
cd /app
PYTHONPATH=/app /app/.venv/bin/python - <<'PY'
import db
conn = db.get_connection()
try:
    row = db._execute(conn, 'SELECT COUNT(*) AS n FROM "MemberSafetyAction"').fetchone()
    print('Safety table available. Saved actions:', row['n'])
finally:
    conn.close()
PY
```

If the table is missing, stop the mobile rollout and check migration/startup logs. Do not delete members.

## 3. Build Android and iOS

Open [Codemagic](https://codemagic.io/apps) → Dream-Sim → Start new build:

- Branch: **master**, after the merge.
- Android: **DhaShu Android Play Bundle**. Confirm its version code exceeds the last uploaded build; the workflow supplies its build number.
- iOS: **DhaShu iOS TestFlight**, if distributing on iPhone now.
- Verify both builds use the merged commit and the existing production API URL.

Android: Play Console → DhaShu → Test and release → Testing → Internal testing → Create new release → upload new AAB → review and roll out to internal testers. Install/update through the internal-testing link.

iOS: wait for processing in App Store Connect → TestFlight, assign the new build to testers, then update through TestFlight.

Railway alone cannot update installed mobile screens. No account reset is required; install the new build.

## 4. Acceptance check

Use two consented test accounts, without a real restaurant booking/payment:

1. Open match/date details; confirm all three safety actions appear.
2. Submit **Report user**. Pairing remains active; owner sees the report under admin → Problem reports.
3. Confirm the partner cannot see the report or explanation.
4. Submit from the debrief without green flags; reporting works independently of Save feedback.
5. Submit **Report & block**. Both accounts lose the active connection, cannot continue that pair's date/Guru actions, and do not appear to each other in REACH or future matches.
6. Assign the report, add an internal note and resolve it in admin. The block remains.
7. Test cancelling the form and a failed-network retry. No silent success or duplicate report.

Once these pass in the Android build submitted to Google, answer **Yes** to reporting and blocking in Content ratings. This does not establish a Yes answer for chat moderation.

## Validation scope

See final delivery for test counts. Local checks use isolated SQLite and mocked browser requests: no SMS, Signzy, restaurant, payment or production-database requests. Migration SQL is generated and inspected. Live PostgreSQL migration and production smoke checks remain deployment steps. Signed native binaries must be built in Codemagic.
