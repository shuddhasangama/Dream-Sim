# DhaShu

DhaShu is a curated dating app for India by Shuddha Sangama Pvt Ltd, Bangalore.
Members sign up, verify their identity, set their Vision and Stats, and get up to
three matches a week. When both people say yes, the app plans a real first date
and supports them after it.

Developed and maintained by **Scriptonet Analytics**.

---

## What is in this repository

| Part | Folder / entry point | Runs on |
|---|---|---|
| Web app and member API | `app.py`, `api.py` (started by `service_entrypoint.py`) | Railway service **Dream-Sim** |
| Admin console | `admin_dashboard/` | Railway service **dhashu-admin** |
| Background worker (verification, jobs) | `bgv_worker.py` | Railway service **bgv-worker** |
| Mobile app (Android and iPhone) | `mobile/` (Vite + Capacitor) | Google Play / App Store |
| Database schema and migrations | `schema_postgres.sql`, `migrations/` (Alembic) | PostgreSQL 16 |
| Operator tools | `tools/` | Run by hand |
| Documentation | `docs/` | — |

## Tech stack

- **Backend:** Python 3.12, Flask, Gunicorn, PostgreSQL 16
- **Mobile:** JavaScript, Vite, Capacitor 8 (Android and iOS)
- **Providers:** MSG91 (SMS), Signzy (DigiLocker, face check, background checks),
  Razorpay (payments), Firebase (push), OpenAI (Guru and avatar), Sentry (errors)
- **Hosting:** Railway; mobile builds with Codemagic

## Main member journey

1. **Sign up** — phone and password, basic details.
2. **Verify** — DigiLocker, live face check, background checks (court, FIR, employment).
3. **Profile** — Vision (Family, Together, Travel together, Custom), Stats, Chemistry, date preferences.
4. **REACH** — see how many people fit your filters and widen them.
5. **Week** — up to 3 matches (Mon, Tue, Wed). Both say yes → lock-in → calendar → date.
6. **After the date** — feedback, Guru support, relationship stages, or a respectful exit.

## Local setup

Full Windows guide: **[docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md)**

Short version (PowerShell, repo root):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt pytest
.venv\Scripts\python.exe service_entrypoint.py
```

Mobile app:

```powershell
cd mobile
npm ci
npm run dev
```

Local setup never connects to production and never calls live providers.

## Tests

| Suite | Command |
|---|---|
| Python (SQLite) | `.venv\Scripts\python.exe -m pytest -q` |
| Python (PostgreSQL) | `.venv\Scripts\python.exe run_local_postgres_tests.py` |
| Mobile unit tests | `cd mobile; npm test` |
| Mobile build | `cd mobile; npm run build` |
| Browser tests | `cd mobile; npx playwright test` |

CI runs all suites plus security scans (bandit, semgrep, pip-audit, gitleaks)
on every push. Changes reach `master` only through a pull request with all
checks green.

## Build the Android app

```powershell
cd mobile
$env:VITE_API_BASE_URL='https://<api-host>'; npm run sync
cd android
.\gradlew.bat assembleDebug
```

Release builds and signing are done in Codemagic. See
[docs/MOBILE_RELEASE_SETTINGS.md](docs/MOBILE_RELEASE_SETTINGS.md).

## Deploy

- **dhashu-admin** and **bgv-worker** deploy automatically from `master`.
- **Dream-Sim** is updated manually on Railway (Settings → Upstream Repo → Update).
- After each deploy, `/api/v1/ready` must answer `{"status": "ready"}`.

Step by step: [docs/RELEASE_RUNBOOK.md](docs/RELEASE_RUNBOOK.md) ·
Go-live: [docs/GO_LIVE_RUNBOOK.md](docs/GO_LIVE_RUNBOOK.md)

## Documentation

| Topic | Document |
|---|---|
| Handover and overview | [HANDOVER](docs/HANDOVER.md), [ARCHITECTURE](docs/ARCHITECTURE.md) |
| Environment settings | [ENVIRONMENT](docs/ENVIRONMENT.md) |
| Release and go-live | [RELEASE_RUNBOOK](docs/RELEASE_RUNBOOK.md), [RELEASE_CHECKLIST](docs/RELEASE_CHECKLIST.md), [GO_LIVE_RUNBOOK](docs/GO_LIVE_RUNBOOK.md) |
| Providers | [PROVIDERS](docs/PROVIDERS.md), [PAYMENTS](docs/PAYMENTS.md), [PAYMENTS_GO_LIVE](docs/PAYMENTS_GO_LIVE.md), [PUSH](docs/PUSH.md) |
| Security | [SECURITY](docs/SECURITY.md), [KEY_MANAGEMENT](docs/KEY_MANAGEMENT.md), [CLIENT_IP](docs/CLIENT_IP.md), [CERT_PINNING](docs/CERT_PINNING.md) |
| Operations | [INCIDENTS](docs/INCIDENTS.md), [ALERTS](docs/ALERTS.md), [BACKUP_RESTORE](docs/BACKUP_RESTORE.md), [SCALING](docs/SCALING.md), [MIGRATIONS](docs/MIGRATIONS.md) |
| Members' data | [ACCOUNT_DELETION](docs/ACCOUNT_DELETION.md), [STORAGE_DESIGN](docs/STORAGE_DESIGN.md) |
| Mobile | [MOBILE_RELEASE_SETTINGS](docs/MOBILE_RELEASE_SETTINGS.md), [DEEP_LINKS](docs/DEEP_LINKS.md) |
| Product rules | [dating-stage-spec](docs/dating-stage-spec.md) |

## Rules for contributors

- Work on your own `dev/<name>` branch. Never push to `master` directly and never force-push.
- Never commit secrets, keys or real member data. Settings live in Railway variables.
- Never weaken or skip a test to make CI pass.
- Tests never call real providers.

## Contact

- Product owner: DhaShu (Shuddha Sangama Pvt Ltd) — hello@dhashu.com
- Development: Scriptonet Analytics — www.scriptonet.com

© Shuddha Sangama Pvt Ltd. All rights reserved.
