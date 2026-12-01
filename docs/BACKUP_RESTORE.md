# Backups and a tested restore (owner runbook)

**Goal:** know that the nightly backup really brings DhaShu back, without ever touching production.
**Time:** about 30 minutes. **Do this:** once now, then after any big release, and at least every three months.

**Golden rule:** a restore always goes into a **new, separate** Postgres service. Never restore over the production database.

## 1. Check the backups exist (Railway)

1. Railway → the DhaShu project → the **Postgres** service → **Backups**.
2. Check the **schedule** is on (daily), and note the time of the **latest backup**. It should be from the last 24 hours.
3. If there is no schedule, turn on daily backups.
4. **Point-in-time recovery (PITR)** is off today.
   - PITR lets you go back to any minute, not only the nightly copy.
   - Turning it on **restarts the database once** (a minute or two of downtime), so do it at a quiet time and tell testers first.
   - It also uses more storage. Decide, then record the decision in RELEASE_CHECKLIST.md.

## 2. Export the production counts (counts only, no data)

From the project folder on your laptop (PowerShell), in one line:

```powershell
railway run --service Postgres .venv\Scripts\python.exe tools\verify_restore.py export --database-url-env DATABASE_PUBLIC_URL --out prod-counts.json
```

- **What it reads:** row counts per table, the newest time per table and the migration head. No names, numbers, ids or messages.
- **Safety:** the session is read-only, so it cannot change anything.
- **The file:** `prod-counts.json` stays on your laptop. Do not commit it (it is ignored by git).

## 3. Restore into a NEW Postgres service

1. Railway → Postgres → Backups → pick the latest backup → **Restore**.
2. Choose **restore to a new service** (Railway creates a separate Postgres, e.g. `Postgres-restore`). **Never pick the existing production service.**
3. Wait until the new service shows "Active".

## 4. Run the check script against the restored copy

```powershell
railway run --service Postgres-restore .venv\Scripts\python.exe tools\verify_restore.py verify --database-url-env DATABASE_PUBLIC_URL --counts prod-counts.json
```

You see one line per check and a final **RESULT PASS** or **RESULT FAIL**:

| Check | PASS means |
|---|---|
| migration head | The restored database has the same schema version as the code |
| every table exists | No table is missing |
| rows *Table* | Each table's row count is within 5% (plus 5 rows) of production. The backup is a few hours older, so small differences are normal |
| newest times | Shown for you to read: how fresh the backup is |
| foreign keys | No orphan rows (for example, an account whose member is missing) |

**Safety:**
- The script refuses to "verify" the production database itself.
- It never prints row contents.
- It never writes.

**If it says FAIL:**
- **Rows a little lower:** the backup is older than the counts file. Export the counts again closer to the backup time and re-run.
- **A table missing, or the head different:** the backup is from before a migration. Use a newer backup.
- **Orphan rows:** keep the restored service, and send the FAIL lines (they contain no personal data) to the developer.

## 5. Delete the temporary service

Railway → `Postgres-restore` → Settings → **Delete service**. Check that you are deleting the **restore** service, not production.

## 6. Record it

Add one line to RELEASE_CHECKLIST.md: the date, the backup time, RESULT PASS or FAIL, and who ran it.

## Related

- [MIGRATIONS.md](MIGRATIONS.md): schema changes.
- [GO_LIVE_RUNBOOK.md](GO_LIVE_RUNBOOK.md): the go-live steps.
- [INCIDENTS.md](INCIDENTS.md): what to do when something breaks.
