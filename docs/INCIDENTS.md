# Something is broken: incident basics

Keep calm and follow the steps. Write down the time you started.

1. **See it.**
   - A Sentry alert, a member report (Admin → Problem reports) or a failed health check.
   - Note what is broken, since when, and for whom (everyone, or one city or one step).
2. **Is it a provider?** Admin → **Provider status** → *Check now* on the provider that step uses ([PROVIDERS.md](PROVIDERS.md)). If the provider is down, the app already shows a calm message; tell testers and wait, or fix the setting it names.
3. **Read the logs.**
   - Railway → the service (web, worker or admin) → Logs, around the time from step 1.
   - Each error has a reference (for example `DC-L8WW-L6`) that matches what the member saw.
   - Sentry shows the same reference with the stack trace.
   - Personal data is never in the logs; don't paste member details into chats.
4. **Roll back if a release caused it.**
   - Railway → service → **Deployments** → the last good deployment → **Redeploy**. This takes a few minutes and doesn't touch the database.
   - Do it for each service the release changed.
   - Migrations only add things, so the older code still runs on the newer database (MIGRATIONS.md).
5. **Check it is fixed.**
   - `/api/v1/ready` says ready.
   - Repeat the action that failed.
   - Sentry shows no new events.
6. **Tell people.** Tell the testers or members affected what happened and that it is fixed, in plain words.
7. **Write it up** (10 minutes): what happened, when, the cause, what fixed it, and one thing to stop it happening again. Keep it with the release notes.

**Data loss or a broken database:** don't experiment on production. Follow [BACKUP_RESTORE.md](BACKUP_RESTORE.md): restore to a NEW service first, check it, then decide.

**Alerts and who gets them:** [ALERTS.md](ALERTS.md).
