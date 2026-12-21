# DhaShu neighbourhoods

## Run the catalogue

Sign in as an owner and open **Growth → City readiness → Bangalore → Neighbourhoods**. Search by name, zone or landmark. Choose **Add neighbourhood** or **Edit**, set the coordinates and switches, then save. Renaming keeps the original ID. If another owner saved first, reopen the city before editing again.

- **Active** controls whether the area can appear in new choices. Deactivation keeps its name on saved profiles.
- **Signup** covers personal meeting preferences in signup and Stats. **REACH** controls the separate optional partner filter. **Waitlist** controls the public waitlist form.
- **Booking** controls first-date proposals and restaurant choices. Check restaurant capacity and open date plans before disabling an area. A previously agreed first date cannot silently move to another area. If it becomes unavailable, review the booking with support.
- City readiness and provider switches are separate. Adding an area does not launch the city or create a restaurant reservation.

Bengaluru starts with 21 areas for signup, REACH and waitlist. The ten initially enabled for booking are Indiranagar, Koramangala, MG Road, Jayanagar, HSR Layout, Whitefield, Bellandur, Marathahalli, Electronic City and Nagavara. Confirm the reference coordinates and restaurant coverage with operations before launch.

## How matching works

Members can save up to three meeting areas. REACH starts at **Any**. A specific filter requires the other member to have at least one selected area in the same city. Both people's filters still apply. Changing the dating city clears the old area choices. A disabled filter selection never widens a search automatically.

The weekly and daily flows prefer shared bookable areas. When two members in the same city have preferences but no shared bookable area, they must agree on one proposed area before pairing. A counterproposal needs fresh agreement. Only a suggested area is revealed. The first date uses the agreed area without overwriting personal preferences. This does not calculate traffic or travel time.

## Release and verify

1. Integrate the feature branch with the latest partner changes in a test build. Preserve the existing payment, notification and verification settings.
2. Use the project's existing migration process. For an Alembic-managed database, run `python -m alembic upgrade head` and verify `python -m alembic current` includes revision `0027_meeting_areas` or its successor. The migration adds nullable meeting_area fields to Match, DiscoveryProposal and LockIn. For installations using startup schema reconciliation, verify those three columns before serving requests.
3. Deploy the API and admin services against the same database. Ship updated Android and iOS builds together with the API. Older apps cannot answer the new travel prompt. Coordinate the rollout before allowing new introductions.
4. Smoke-test an owner edit in staging. Verify the selection in signup, REACH, the waitlist and booking after refreshing. Check that turning off Booking alone leaves signup intact. Test two profiles without overlap, counterpropose, agree and verify the first-date calendar.
5. Future area edits use the admin screen. `launch_neighbourhoods.json` seeds each city until its first edit. The database then holds the city's catalogue in `AppSetting` with history and an admin audit entry. Booking and waitlist files contain routing metadata. Cached public lists may take up to five minutes to refresh.
