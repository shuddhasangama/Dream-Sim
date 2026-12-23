# Weekly introductions

The member API schedules the first round at Monday noon IST. Each Gunicorn web worker checks the same dating clock used by Week once a minute. The first worker to acquire the weekly database lock processes the round. The completion marker, reciprocal cards, introduction history and queued notifications commit together. A failed round can retry. Opening Week can also trigger the same whole-pool calculation.

## Eligibility

Existing two-way Vision, REACH, account, contact, safety, verification and shared bookable neighbourhood rules apply before ranking. Members in active lock-ins are unavailable. An allocated introduction, even one that was never revealed, excludes the same pair for the rest of this week and the next eight weeks. Count each pair once per week across the ledger, legacy cards and lock-ins.

## Allocation order

For each market and open or upcoming slot, optimise the eligible pairs simultaneously. A member can appear in at most one reciprocal pair per slot and cannot meet the same person in another slot that week.

1. Cover as many members without an introduction this week as possible. Fill remaining available pairings without reducing that coverage.
2. Maximise total compatibility across those pairs.
3. Prefer members with fewer introductions during the preceding eight weeks.
4. Resolve remaining ties using a stable member ordering that changes each week. Neither registration time, payment order nor app-open order enters the ranking.

Slots run in reveal order. There is no promise of three introductions or the highest individual score when other people have limited choices. A later match may disappear after a mutual lock-in. No reassignment of an existing card or change to member decisions is performed.

## Scoring defaults

| Component | Points | Rule |
|---|---:|---|
| Vision | 40 | Eight per shared standard pillar, four per shared intimacy choice |
| Chemistry | 40 | Ten per shared activity rated good or improve, five when either says maybe. Exclude a no or partner indifference on either side |
| Stats | 20 | Four per field with an explicit overlapping answer across languages, diet, cuisine, smoking and drinking |

Missing answers and Any add no points. Religion and marital history remain available as explicit filters. Scores stay internal and are calculated in memory.

## Schedule and operations

- Monday noon to Tuesday noon for Match 1, Tuesday noon to Wednesday noon for Match 2, Wednesday noon to 6 PM for Match 3.
- Hourly catch-up through Tuesday for unallocated members, with existing slots protected. New entrants on Wednesday wait for the following week.
- Future cards wait until their reveal window for a notification. Existing push preferences, retry deduplication and visibility checks still apply.
- The manual simulation clock drives simulation matching. Independent rehearsals, fixed pairs and daily discovery retain their separate flows.
- Check the web service logs for scheduler startup and completed rounds. The last processed simulated hour is stored as weekly.allocation.last in AppSetting. No additional service, environment variables, database migration or mobile build is required.
- The solver uses a dense matrix per city. Monitor allocation duration and memory as the largest city grows. The local benchmark isolates computation from database writes and push jobs.
