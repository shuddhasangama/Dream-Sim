# Manual date bookings — release and operation

Prepared 7 December 2026. This release adds to the existing admin and app; it has not been deployed to Railway or the app stores by this task.

## What changes

| Surface | Behaviour |
|---|---|
| Admin → Dates → Date bookings | Restaurants & slots, Rules & priorities, Booking queue, History. Owner access and the existing login/CSRF protection. |
| Restaurant inventory | Enter a restaurant, city, neighbourhood, address, Google Maps URL, cuisines, supported diets, date/meal, estimated food cost, tables for two and display priority. Draft or Published. Copy an option for another date. |
| City rules | Bangalore/Bengaluru, Delhi and Mumbai. Optional neighbourhood overrides. Required / Optional / Off for neighbourhood, budget and cuisine; history records each save. |
| Defaults | Budget required; neighbourhood and cuisine optional. City, shared time and dietary suitability always required. Lunch before coffee, breakfast and dinner, after considering available suitable restaurants. |
| Calendar | Suitable restaurant availability ranks shared slots first. Either member confirms an already shared slot; no second confirmation. Existing payment and availability requirements stay in effect. |
| App restaurant card | Name, area, estimated price and preference-fit chips. “Cuisine differs” appears amber. “Info & location” expands details and the admin-entered Google Maps link. |
| Selection | **Select for both** allocates one table atomically. Either member can select; the other sees the same selection. Retrying does not allocate twice. Competing couples cannot consume the same final table. |
| Operations | Queue shows dates with no suitable options, dates waiting for selection, and selected tables needing restaurant confirmation. Admin records the restaurant confirmation reference. |

“Selected” means allocated within DhaShu. “Restaurant confirmed” means an administrator has obtained confirmation from the restaurant. Publishing an option does not claim a reservation. No restaurant deposit is collected by this feature.

## 1. Publish the code to master

Use this checkout, which contains the completed change, rather than the older dirty `dhashu-phase2` checkout:

```powershell
Set-Location 'C:\DreamContractLocalBKP\ChatGPT\dhashu-user-safety-release'
git status --short
git fetch origin
git merge origin/master
git push origin HEAD:master
git rev-parse --short HEAD
```

The status should be clean before the merge. If a merge reports conflicts, resolve them before pushing; do not force-push. This retains any newer master changes.

## 2. Deploy the backend and existing admin service

1. Railway → **Dream-Sim** → Deployments: verify the deployed commit matches the SHA above.
2. Railway → the service serving **admin.shuddhasangama.org**: deploy the same commit. Keep its existing domain, database, authentication and start command.
3. Keep `DHASHU_RESTAURANT_MODE` at its existing value until both new mobile builds are ready. The admin can preload inventory while member access is off.
4. Database migration: `0022_manual_restaurants` adds four tables and one index. It does not reset users or modify existing verification rules.
   - If Alembic is already used, let the configured `python -m alembic upgrade head` pre-deploy command run. Confirm `python -m alembic current` reports `0022_manual_restaurants`.
   - If still using automatic schema initialization, the updated `schema_postgres.sql` creates these tables on initialization. Do not stamp or switch migration strategies just for this release.
5. In the Dream-Sim Railway console, verify the tables, without changing data:

```bash
cd /app
/app/.venv/bin/python - <<'PY'
import db
conn = db.get_connection()
try:
    for table in ('ManualBookingRule', 'ManualRestaurantSlot', 'ManualRestaurantAllocation', 'ManualBookingHistory'):
        print(table, len(db.fetch_all(conn, table)))
finally:
    conn.close()
PY
```

If a table is missing and automatic initialization is the existing deployment method, run the existing initializer once in the Dream-Sim console:

```bash
/app/.venv/bin/python - <<'PY'
import db
conn = db.get_connection()
try:
    db.init_db(conn)
finally:
    conn.close()
PY
```

The app and admin must use the same application database. No reset or user deletion is needed.

## 3. Preload options in admin

1. Open [DhaShu admin](https://admin.shuddhasangama.org/) and sign in as Owner.
2. **Dates → Date bookings → Restaurants & slots**.
3. Select the city and optionally a neighbourhood.
4. **Add restaurant option**. Enter the restaurant, Maps link, cuisine/diet support, date, meal and estimated food price in INR. The price should include applicable restaurant charges; DhaShu stage fees remain separate.
5. Enter **tables for two available to DhaShu**, not the restaurant’s overall capacity.
6. Save as **Draft** while checking details; edit to **Published** when ready to offer it.
7. **Rules & priorities**: keep defaults initially, or set city/neighbourhood rules. Lower priority numbers appear first. A neighbourhood save overrides its city policy; other neighbourhoods inherit the city/default policy.
8. **Booking queue**: see the couple’s saved preferences and dates needing options. Use the existing member-detail links when necessary.

Time slots match the app’s existing fixed times: breakfast 09:00, lunch 13:00, coffee 17:00, dinner 19:30 IST. Friday supports coffee/dinner. Match inventory to the actual date shown in the app. A simulated clock pointing to a past weekend will not offer future inventory; this release does not switch the app’s clock or launch configuration.

## 4. Build and distribute both mobile apps

Codemagic → Dream-Sim → **Start new build** → branch **master**:

| Platform | Workflow | Machine |
|---|---|---|
| Android | **DhaShu Android Play Bundle** | **macOS M2 (workflow default)** |
| iOS | **DhaShu iOS TestFlight** | **macOS M2 (workflow default)** |

Use the existing Google Play testing track and TestFlight distribution process. Both platforms need a new build because the calendar/card UI and client capability header changed. There are no new native plugins or signing credentials.

Older installed apps do not get manual restaurant cards; a direct request asks them to update. They are never shown real allocations inside the old simulation payment interface. Ask testers to install the new build before activation.

## 5. Enable and smoke-test

After new builds are available, Railway → **Variables**, on both Dream-Sim and the existing admin service:

```text
DHASHU_RESTAURANT_MODE=manual
```

Deploy the variable changes. No new restaurant-provider key is required. The manual adapter is independent of `DHASHU_BOOKING_COORDINATION_ENABLED`; do not change unrelated Signzy, Razorpay or verification settings for this feature.

Use a new date-planning cycle in the updated app:

1. Both test members save date preferences and overlapping availability through the existing flow.
2. Confirm that restaurant-backed slots rank ahead of others.
3. Either member selects a shared slot; the other sees that plan without confirming again.
4. Check a restaurant’s fit chips and open **Info & location → Open Google Maps**.
5. Select once. The other member must see **Selected. Team confirmation pending.**
6. Confirm that a different couple cannot select a capacity-one option already allocated.
7. Admin → Booking queue → enter a restaurant confirmation reference → **Mark restaurant confirmed**.
8. Refresh the app’s restaurant card and verify the confirmation/reference.

Existing plans created before manual mode retain their original booking snapshot; they are not silently converted. Use a new cycle for this smoke test. Do not delete accounts.

## Deliberately deferred

- Timed holds, automatic expiry, releases and member reselection.
- Direct restaurant-provider API calls, restaurant payments and automatic refunds.
- Changing existing signed date playbooks or removing their signatures/payment gates.

A cancelled/closed date keeps its allocated table and appears for manual follow-up. Contact the restaurant before any operational cancellation. Allocated inventory details cannot be rewritten; only visibility, priority and capacity (never below selected tables) can change. Account deletion clears the member’s private booking preferences without making a table available again. Bulk user purge refuses to remove manual selections without reconciliation.

## Verification and limits

- Mobile suite: 581 passing tests.
- Existing booking/planning/provider regression suite: 44 passing tests.
- Manual booking/admin, account-deletion and API-abuse checks passed locally, including competing allocation and stale-option handling.
- Admin permission/audit and migration checks passed where locally executable. Seven PostgreSQL integration checks were skipped because no isolated PostgreSQL test instance was configured; no live database was tested or changed.
- Desktop and narrow-screen admin previews and 390px app card previews inspected; web bundle builds successfully.
- Native device/real restaurant acceptance checks remain the smoke test above. Signzy/Razorpay production readiness is a separate launch prerequisite.

## Code boundaries

`manual_restaurants.py` separates rules, inventory validation, preference comparison, slot ranking, allocation and admin confirmation. The existing `restaurant_service` dispatches to it only in manual mode. A future hold/provider adapter can be added without replacing admin authentication, the calendar agreement flow or the mobile restaurant-card endpoint.
