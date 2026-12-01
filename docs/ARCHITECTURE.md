# Architecture

## The pieces

| Piece | What it is | Code |
|---|---|---|
| **App** | The member app for Android (and later iPhone), built with Capacitor. It talks only to the web service's `/api/v1` | `mobile/` |
| **Web** (Dream-Sim) | Flask: the member API (`/api/v1`), the older web pages (kept: decision dec-web), payment pages and provider webhooks | `app.py`, `api.py` and the `*_api.py` / `*_service.py` modules |
| **Worker** (bgv-worker) | Background jobs: Signzy checks, Guru replies (when async), push sending, reminders, retention clean-up | `bgv_worker.py`, `provider_jobs.py` |
| **Admin** (dhashu-admin) | The operator console: members, sessions, payments, verification, cities, Provider status. Owner, support and marketing roles, two-factor sign-in, audited | `admin_dashboard/` |
| **Postgres** | One database, with schema changes through Alembic (`migrations/`). The admin reads through a limited reporting role | `schema_postgres.sql`, `migrations/` |

**One code base, three services.** Web and worker run the same code. `service_entrypoint.py` starts the right process from `DHASHU_PROCESS_ROLE`. It starts Sentry first, refuses unsafe settings in production (`prod_guard.py`), prepares the schema once, then starts Gunicorn or the worker.

## Data flow

```mermaid
flowchart LR
  subgraph Phone
    A[DhaShu app]
  end
  subgraph Railway
    W[Web: Flask API + web pages]
    K[Worker: background jobs]
    D[(Postgres)]
    M[Admin console]
  end
  A -- HTTPS /api/v1, bearer session --> W
  W <--> D
  K <--> D
  M -- reporting role, read mostly --> D
  W -- jobs table --> K
  W -- OTP --> MSG91[MSG91]
  W -- orders, webhooks --> RZ[Razorpay]
  K -- identity and background checks --> SZ[Signzy]
  W -- DigiLocker consent --> SZ
  K -- Guru replies, avatars --> OA[OpenAI]
  K -- push --> FB[Firebase Cloud Messaging]
  W & K & M -- errors, scrubbed --> SE[Sentry]
  FB -. notification .-> A
```

## How a request is kept safe

1. **Sign-in:** an SMS code (MSG91) or a password. Sessions are revocable and tied to the device; using an old refresh token again signs the member out everywhere.
2. **Every route checks auth and ownership.** `docs/ROUTE_INVENTORY.md` lists every route and who may call it; `test_security_suite.py` proves each one refuses strangers.
3. **Limits:**
   - per number, per IP and per device budgets;
   - a password lock after 5 tries;
   - OTP back-off.
4. **Payments:** the server decides every price (`billing_catalog.py`), and a payment counts only after Razorpay's signature or webhook is verified.
5. **Data at rest:**
   - member fields and push tokens are encrypted (Fernet keys, rotation in KEY_MANAGEMENT.md);
   - phone lookups use a keyed hash;
   - identity documents stay with Signzy.
6. **Errors:** Sentry gets error codes and scrubbed context, never personal data.

## Where the main rules live (one source each)

| Rule | Module |
|---|---|
| Prices and products | `billing_catalog.py` |
| Cities and their names | `launch_cities.py` |
| Error messages members see | `mobile/src/errorCatalogue.json` (and `error_codes`) |
| Who may see REACH and who fits whom | `reach_access.py`, `matching.py` |
| Journey stages | `journey.py`, `journey_api.py` |
| Push events and their text | `push_service.EVENTS` |
| Icons | `mobile/src/icons.js` (web copy `web_icons.py`, generated) |
