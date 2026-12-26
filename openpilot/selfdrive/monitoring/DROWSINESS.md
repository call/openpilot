# Drowsiness monitoring

This branch suggests breaks on long drives and logs drowsiness signals. The goal of stage 2 is to use those signals to suggest a break when the driver looks tired.

Last updated: 2026-12-25.

## Status

| Stage | Scope | State |
|---|---|---|
| 1 | Break reminder from driving time, and signal logging | Built and tested on a computer. Not yet run on a device or in a car. |
| 2 | Break suggestion from drowsiness signals | Not started. Needs logs from real drives. |

## What stage 1 does

- Shows "Time for a Break" after 2 hours of driving, or 90 minutes at night, and repeats every 30 minutes.
- Treats 15 minutes without driving as a break. Shorter stops pause the timer. A device restart clears it.
- Publishes `drowsinessState` once a second. It is in both the full logs (rlog) and the small logs (qlog).
- Never alerts on the drowsiness signals.

| File | Purpose |
|---|---|
| `drowsiness.py` | Timer, signals, and all time limits |
| `drowsinessd.py` | Process that reads the camera scores and publishes `drowsinessState` |
| `test_drowsiness.py` | Timer and signal tests |
| `../selfdrived/tests/test_break_reminder.py` | Alert priority and failure tests |
| `../../cereal/custom.capnp` | `DrowsinessState` fields |

## Rules to keep

1. Do not change `policy.py` or `dmonitoringd.py`. This feature adds suggestions and must not weaken or delay driver monitoring. comma bans forks that weaken it. See `docs/SAFETY.md`.
2. Driver monitoring alerts take priority over anything from this feature.
3. Losing `drowsinessd` must not disengage openpilot. `OPTIONAL_PROCESSES` and the `ignore` list in `selfdrived.py` provide this.
4. When the eyes are not visible, report the signal as unavailable. Never report it as "not drowsy".

## Finish stage 1 on a device

- [ ] Install from `installer.comma.ai/call/drowsiness-break-reminder`. This address is untested. The device compiles the branch on first start.
- [ ] While parked, confirm openpilot starts without errors and `drowsinessd` is running.
- [ ] On a short drive, confirm openpilot engages normally and `drowsinessState` is in the log.
- [ ] Look at the reminder on the device screen. To see it quickly, lower `DRIVE_LIMIT_DAY` temporarily.
- [ ] Measure the CPU use of `drowsinessd`. The 4% budget in `test_onroad.py` is a guess.
- [ ] Decide whether to move the feature onto the 1.0 release. This branch is based on `master` at `8acf04083`, which includes unreleased changes.

## Stage 2 plan

### 1. Collect drives

- Save normal drives from different times of day, with and without glasses.
- After each drive, write down the route, the time, and how sleepy the driver felt on a 1 to 9 scale (the Karolinska Sleepiness Scale).
- Do not drive tired to collect data. Use drives that already happened.
- Older drives also work. `driverStateV2` holds the raw scores, at 20 Hz in rlogs and 2 Hz in qlogs. The 2 Hz rate is enough for the share of time with eyes closed, but not for blink length.

### 2. Check that the camera model sees enough

Do this before writing any alert. For each drive, look at `eyesObserved` and compare the eye and sleep scores with the cabin video, if it was recorded.

Stop here if the model often misses closed eyes, for example with the head tipped back. No threshold fixes a missed detection. The options then are camera position, or reporting the drive to comma.

### 3. Build an offline scoring script

Feed logged `carState` and `driverStateV2` messages through `DrowsinessMonitor` and print the signals over time. The class has no messaging code, so the same code runs offline and on the device. Use `rightDriverData` when `driverMonitoringState.isRHD` is true.

### 4. Choose the signals

| Signal | Status | Question to answer |
|---|---|---|
| Eye closure compared with baseline | Logged | Does it rise on tired drives and stay flat on alert ones? |
| Long blinks per minute | Logged as a total | Is 0.5 seconds the right length? |
| Short sleep detections | Logged as a total | How many are false, such as looking down? |
| Head nods | Not logged | Can a slow drop and quick recovery be told apart from a glance down? |
| Driving time and night | Logged | Should they lower the threshold? |

Published drowsiness thresholds for eye closure (PERCLOS) do not carry over directly. They measure how far the eyelid is closed, and openpilot's score is the probability that the eye is closed.

The baseline comes from the first 10 minutes with visible eyes. It is wrong if the driver starts the drive tired, so also consider a baseline kept across drives.

### 5. Set and test the threshold

- Choose the threshold on some drives and test it on others.
- Agree on an acceptable false alarm rate first. Suggested starting point: no more than one false suggestion in 10 hours of alert driving.
- Require the signal to last for minutes, not seconds.

### 6. Add the alert

- Run it silently first: log when it would have fired, and review a few weeks of drives.
- Then add a separate event, such as "You Seem Tired / Consider a break", with a priority below driver monitoring and a long wait between repeats.
- Test the priority, a stopped process, and hidden eyes.
- Consider a settings toggle. Stage 1 has none.

## Known limits

- The timer counts any gear except park as driving. If a car does not report its gear, the timer runs whenever the car is on.
- Night uses solar time from GPS longitude, so it can differ from clock time by an hour or more. Without GPS, the 2-hour limit applies.
- The session is saved once a minute, so a restart can lose up to a minute.
- The 3-minute eye window is not saved across restarts.
- Signal timing assumes 20 camera frames a second. Dropped frames make closures look shorter.

## Update from upstream

`breakReminder @107` in `log.capnp` uses the next free event number, and comma may use the same number later. When that happens, give `breakReminder` a new number. Logs recorded before the change then show the wrong event name.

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
2. Repeat with `drowsinessd` marked as stopped in `managerState` and a reminder injected. `enabled`, `active`, `state`, and `engageable` should not change.

Both checks passed for stage 1 on `regen1455E3B4BDF|2025-04-09--03-26-06--0`. On macOS, the replay needs the `fork` start method, and its cleanup raises a `ProcessLookupError` that can be ignored.
