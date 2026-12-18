# Manual dating clock

One shared time for the internal group. Existing accounts, matches, signatures and dates stay in place. The script only updates the clock and its audit history. Phones follow the usual journey on refresh. Sign-in, security tokens, payments and Signzy continue to use real time.

## One-time setup

Use the internal Dream-Sim service in Railway's simulation environment. Deploy the commit containing manual_clock.py first. Set the following variables together. Replace START with the current held checkpoint in India time, formatted YYYY-MM-DDTHH:00. Use an unused start for a new run. Reusing a start resumes its last saved position.

```env
DHASHU_SIMULATED_CLOCK=false
DHASHU_ASYNC_TEST=false
DHASHU_ACCELERATED_TEST=false
DHASHU_TEST_REPEAT=false
DHASHU_MANUAL_CLOCK_START=START
```

Keep the seed unchanged after setup. The old accelerated start week and UTC time are ignored. Production refuses this override. To return to real time, remove DHASHU_MANUAL_CLOCK_START and leave the other four switches off. Reconcile future-dated test records separately before a public release.

## Operator commands

Open the Dream-Sim shell once from a linked PowerShell directory.

```powershell
& "$env:APPDATA\npm\railway.cmd" ssh -e simulation -s Dream-Sim
```

View the current time and upcoming stages inside that shell.

```sh
python manual_clock.py status
```

Once everyone is ready, advance one checkpoint. Repeat whenever needed.

```sh
python manual_clock.py next
```

With multiple operators, include the exact current timestamp printed by status to prevent a double advance. These timestamps illustrate a fresh February test database only.

```sh
python manual_clock.py next --expect 2026-02-02T10:00
```

To deliberately skip stages, set a later whole hour in IST.

```sh
python manual_clock.py set 2026-02-05T12:00
```

## What changes

Monday 10 AM starts the week. The previous Reality Check closes at 11 AM. Match windows start at noon on Monday, Tuesday and Wednesday. Availability starts Wednesday at 6 PM, planning Thursday at noon and agreements Thursday at 6 PM. The script includes each pending or confirmed weekend date and its debrief, rounding to the app's whole hours. Sunday at 9 PM opens Reality Check where eligible.

Check that both testers have completed their steps before advancing. The clock cannot consent, sign, change partners or complete debriefs. Crossing a deadline can close a window. Each new week starts with fresh availability. Eligible new members joining from Wednesday wait until the next matching week. One clock serves all pairs, including members who are offline. A late tester cannot pause just their own pair.

For a fresh database, Monday 2 February 2026 at 10 AM works as a start. Avoid backdating an existing group. An earlier date can strand future plans or reuse historical weeks.
