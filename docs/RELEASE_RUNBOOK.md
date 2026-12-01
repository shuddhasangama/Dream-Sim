# Release runbook (branch to APK)

Short steps. The detailed checks are in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md); first-time live payments are in [GO_LIVE_RUNBOOK.md](GO_LIVE_RUNBOOK.md).

1. **Branch.**
   - Work happens on `dev/<name>`, never on `master`.
   - Before pushing, run the tests locally (LOCAL_SETUP.md, "Tests").
2. **CI.**
   - Push the branch.
   - GitHub Actions runs the Python tests, the PostgreSQL tests, the app tests, the browser tests, gitleaks, pip-audit, npm audit, bandit and semgrep.
   - Wait for green. A red run is fixed on the branch, never skipped.
3. **Pull request.** Open a PR to `master`. Read the diff and the PR checklist. Someone other than the author reviews it.
4. **Merge.** Merge the PR (a merge commit).
5. **Deploy: Dream-Sim Upstream Update.**
   - Run the "Dream-Sim Upstream Update" workflow; it deploys `master` to Railway.
   - Railway rebuilds web, worker and admin.
   - The start-up step applies any new migration (MIGRATIONS.md).
6. **Health.**
   - `/api/v1/ready` says ready.
   - The Railway logs show no start-up errors. The start-up log lists the payment mode, push status and Sentry.
   - Admin → Provider status: *Check now* on the providers this release touched.
7. **Railway settings.** Add or change any new setting named in the release notes. Each service's list is in [ENVIRONMENT.md](ENVIRONMENT.md) and HANDOVER.md.
8. **APK.**
   - Codemagic → the release workflow → start a build from `master`.
   - Install the APK on a test phone: sign in, open each tab, make one test payment if billing is in test mode.
   - Then publish it to the testing track.

**Rollback:** see [INCIDENTS.md](INCIDENTS.md), step 4. In short, Railway → service → Deployments → the previous good deployment → **Redeploy**.
