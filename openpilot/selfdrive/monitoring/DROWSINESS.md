# Drowsiness monitoring

This branch suggests breaks, warns when the driver looks drowsy, and sounds an alarm when the driver appears to be asleep. It adds to driver monitoring and does not replace it. No alert here makes it safe to drive tired.

Last updated: 2026-12-26.

## Status

| Part | State |
|---|---|
| Break reminder from driving time | Built. Tested on a computer only. |
| Sleep alerts with the head tipped back | Built. Worked in a car at night. |
| Sleep alerts for closed eyes in daylight | Built. Tested on recorded drives, not yet in a car. |
| Parked test in the driver camera preview | Built. Tested with recorded camera scores, not yet with the live camera. |
| Signal logging for tuning | Built. Tested on a computer only. |

## What it does

| Level | Trigger | Alert |
|---|---|---|
| Break reminder | 2 hours of driving, or 90 minutes at night, then every 30 minutes | "Time for a Break", one chime |
| Suspected drowsiness | Sleep posture for 8% of the last 5 minutes (24 seconds in total), at most every 15 minutes | "You Seem Drowsy", one chime |
| Possible sleep | Sleep posture for 8 of the last 10 seconds, or closed eyes for 4.5 of the last 5 | "Are You Awake?", one chime |
| Likely sleep | 5 seconds later, unless the driver has looked normal for 80% of the last 2 seconds | "WAKE UP", loud alarm until it has |

Sleep posture means all of these at once: a face is found, at least one eye is hard to see, the average closed-eye score is above 0.5, and the head is tipped back more than 0.17 rad from the driver's usual position. Driver monitoring misses this case. Its closed-eye check needs both eyes clearly visible, and looking up never counts as distracted.

Closed eyes means both eyes are visible, without sunglasses, and the closed-eye score is above 0.6 and at least 0.3 above the driver's usual level. The head can be in any position. The usual level is the median of the last 5 minutes and needs 60 seconds of visible eyes first.

> [!WARNING]
> The closed-eye check works in daylight only. Open eyes score about 0.3 by day and 0.6 in the dark, and closed eyes score 0.7 to 0.85. In the dark, only the head-back check works, so upright closed eyes give no alert.

- The usual head position is the average since the last break, from frames where both eyes are visible. Sleep alerts start after 60 seconds of those frames.
- Sleep alerts work with openpilot engaged or not, above 10 km/h. They only inform. They do not slow the car or disengage.
- 15 minutes without driving counts as a break. Shorter stops pause the timer. A device restart clears it.
- `drowsinessState` is published once a second and when an alert level changes. It is in the full logs (rlog) and the small logs (qlog).

| File | Purpose |
|---|---|
| `drowsiness.py` | Timer, alerts, signals, and all limits |
| `drowsinessd.py` | Process that reads the camera scores and publishes `drowsinessState` |
| `test_drowsiness.py` | Timer, alert, and signal tests |
| `../selfdrived/tests/test_break_reminder.py` | Alert priority and failure tests |
| `../../cereal/custom.capnp` | `DrowsinessState` fields |

## Test while parked

Do not close your eyes on the road to test this. The driver camera preview runs the same alerts as if the car were moving. On the comma four, park in daylight, turn the car off, and open "driver camera preview" in the device settings.

1. Keep your eyes open until the screen shows "ready: close your eyes", about a minute.
2. Close your eyes. "Are You Awake?" sounds after about 5 seconds and "WAKE UP" about 5 seconds later.
3. Open your eyes. The alarm stops within about 2 seconds.

"too dark for this test" means the light is too low for the check. The preview does not change the break timer.

## Rules to keep

1. Do not change `policy.py` or `dmonitoringd.py`. This feature adds suggestions and must not weaken or delay driver monitoring. comma bans forks that weaken it. See `docs/SAFETY.md`.
2. The two loud driver monitoring alerts must stay audible and visible. The "WAKE UP" alarm may outrank only the quiet first one.
3. Losing `drowsinessd` must not disengage openpilot, but the driver must be told. "Drowsiness Alerts On" shows at the start of a drive, and "Drowsiness Alerts Off" plays a chime if the process stops. `OPTIONAL_PROCESSES` and the `ignore` list in `selfdrived.py` provide this.
4. Hidden eyes are not a sign that the driver is alert. Report eye closure as unavailable, and treat hidden eyes with the head tipped back as a warning sign.

## Check on a device

- [ ] Install from `installer.comma.ai/call/drowsiness-break-reminder`. This address is untested. The device compiles the branch on first start.
- [ ] While parked, confirm openpilot starts without errors and `drowsinessd` is running.
- [ ] On a short drive, confirm openpilot engages normally and `drowsinessState` is in the log.
- [ ] Look at each alert on the device screen. To see the reminder quickly, lower `DRIVE_LIMIT_DAY` temporarily.
- [ ] While parked, listen to the "WAKE UP" sound and confirm it is loud enough.
- [ ] Measure the CPU use of `drowsinessd`. The 4% budget in `test_onroad.py` is a guess.
- [ ] Decide whether to move the feature onto the 1.0 release. This branch is based on `master` at `8acf04083`, which includes unreleased changes.

## Results on recorded drives

`DrowsinessMonitor` was run on 12.4 hours of recorded driving by one driver, 53 drives, at the full 20 Hz.

- One drive had a confirmed long spell of missed sleep posture. The first loud alarm came about 26 minutes before it and the first drowsiness warning about 20 minutes before it. During the spell, the loud alarm came about 17 seconds in.
- Three other drives got a drowsiness warning, and the loud alarm would have sounded 5 times on them. The driver thinks they may have been tired on two of those drives. The third, with 3 of the 5 alarms, is unknown.
- The other 49 drives had no sleep alerts.

The limits were chosen using these same drives, so these numbers are a best case. Nobody heard the chime in the recordings, so the count of loud alarms is a worst case.

The share of time with eyes closed, a common drowsiness measure, did not separate drowsy from alert driving here.

### Closed eyes in daylight

The recorded drives include one clear daytime episode of closed eyes, about 11 seconds, and one probable episode of about 28 seconds. Neither got an alert before this check. Driver monitoring missed the first because the score reached about 0.83 and its limit is 0.865.

The closed-eye check was run on 14.7 hours, 57 drives, of which 3.2 hours were in daylight:

- Both episodes get the warning and the loud alarm. In the first, the warning comes about 5 seconds in. In the second, the score rises slowly and the warning comes about 22 seconds in.
- It adds alerts at 4 other times: 1 in daylight and 3 after dark. Two of the 4 reach the loud alarm. Whether the eyes were closed is unknown.
- Lowering the required rise from 0.3 to 0.27 doubles the number of alerts.

The limits were chosen on these same drives, so these numbers are a best case.

## Next steps

1. Collect new drives with this version installed. After each one, note how sleepy the driver felt on a 1 to 9 scale (the Karolinska Sleepiness Scale). Do not drive tired to collect data.
2. Count false alarms on the new drives. Suggested limit: no more than one loud alarm in 10 hours of alert driving.
3. Look for other sleep postures, such as the head dropping forward with the eyes partly closed. Driver monitoring catches some of these, but only past its own limits.
4. Decide whether an ignored "WAKE UP" alarm should also slow the car, as driver monitoring does. This changes vehicle control, so it needs its own design and safety testing.
5. Consider a settings toggle.

## Known limits

- The timer counts any gear except park as driving. If a car does not report its gear, the timer runs whenever the car is on.
- Night uses solar time from GPS longitude, so it can differ from clock time by an hour or more. Without GPS, the 2-hour limit applies.
- The session is saved once a minute, so a restart can lose up to a minute.
- The 3-minute eye window is not saved across restarts.
- If the eyes stay closed for more than half of the last 5 minutes, or of the time since the check started, closed becomes the usual level and the alarm stops.
- A sudden change to darkness, such as a tunnel, can look like closed eyes. This is untested.
- The sleep alerts are tuned on one driver. Sunglasses, other seating positions, and other drivers are untested.
- A driver who starts the drive with the head tipped back gets a wrong usual position.
- Signal timing assumes 20 camera frames a second. Dropped frames make closures look shorter.

## Update from upstream

Events 107 to 112 in `log.capnp` use the next free numbers, and comma may use the same numbers later. When that happens, renumber these events. Logs recorded before the change then show the wrong event name.

## Test

Set up the environment with `tools/op.sh setup`, activate it, and build with `scons`. Then run:

```bash
python tools/test_runner.py \
  openpilot/selfdrive/monitoring \
  openpilot/selfdrive/selfdrived
```

On macOS, `test_recv_one_retry` in `openpilot/cereal` fails with or without these changes.

Before each release of this branch, also replay a real drive through `selfdrived` and compare it with `master`:

1. Replay a segment from `test_processes.py` with `replay_process_with_name("selfdrived", ...)` on both versions. The output should be identical.
2. Repeat with `drowsinessd` marked as stopped in `managerState` and each alert injected. `enabled`, `active`, `state`, and `engageable` should not change.

Both checks passed on `regen1455E3B4BDF|2025-04-09--03-26-06--0`. On macOS, the replay needs the `fork` start method, and its cleanup raises a `ProcessLookupError` that can be ignored.
