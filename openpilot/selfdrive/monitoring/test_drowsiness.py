import datetime
from dataclasses import asdict

from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import log, messaging
from openpilot.common.realtime import DT_DMON
from openpilot.selfdrive.monitoring.drowsiness import DriveSession, DrowsinessMonitor, is_night

MINUTE = 60.
HOUR = 60 * MINUTE


def driver_data(closed=False, asleep=False, face=True, sunglasses=False):
  d = log.DriverStateV2.new_message().leftDriverData
  d.faceProb = d.leftEyeProb = d.rightEyeProb = float(face)
  d.leftBlinkProb = d.rightBlinkProb = float(closed)
  d.sunglassesProb = float(sunglasses)
  d.sleepProb = float(asleep)
  return d


def drive(monitor, start, duration, driving=True, night=False):
  """Returns the end time, and the minutes into this stretch at which a break was suggested."""
  reminders = [s for s in range(int(duration)) if monitor.update_drive_time(start + s, driving, night)]
  return start + duration, [round(s / MINUTE) for s in reminders]


def watch(monitor, seconds, **kwargs):
  d = driver_data(**kwargs)
  for _ in range(round(seconds / DT_DMON)):
    monitor.update_eyes(d)


def signals(monitor):
  msg = messaging.new_message('drowsinessState').drowsinessState
  monitor.fill_msg(msg)
  return msg


class TestBreakReminder(OpenpilotTestCase):
  def test_day_and_night_limits(self):
    assert drive(DrowsinessMonitor(), 0., 3.2 * HOUR)[1] == [120, 150, 180]
    assert drive(DrowsinessMonitor(), 0., 2.2 * HOUR, night=True)[1] == [90, 120]

  def test_nightfall_applies_the_shorter_limit(self):
    monitor = DrowsinessMonitor()
    t, reminders = drive(monitor, 0., 100 * MINUTE)
    assert reminders == []
    assert drive(monitor, t, 10 * MINUTE, night=True)[1] == [0]

  def test_short_stop_does_not_count_as_a_break(self):
    for parked_with_car_on in (True, False):
      monitor = DrowsinessMonitor()
      t, _ = drive(monitor, 0., 110 * MINUTE)
      if parked_with_car_on:
        t, _ = drive(monitor, t, 10 * MINUTE, driving=False)
      else:
        t += 10 * MINUTE
      assert drive(monitor, t, 15 * MINUTE)[1] == [10]

  def test_break_restarts_the_timer(self):
    for parked_with_car_on in (True, False):
      monitor = DrowsinessMonitor()
      t, _ = drive(monitor, 0., 110 * MINUTE)
      if parked_with_car_on:
        t, _ = drive(monitor, t, 16 * MINUTE, driving=False)
        assert signals(monitor).driveTime == 0
      else:
        t += 16 * MINUTE
      assert drive(monitor, t, 121 * MINUTE)[1] == [120]

  def test_timer_survives_a_restart(self):
    monitor = DrowsinessMonitor()
    t, _ = drive(monitor, 0., 110 * MINUTE)
    restarted = DrowsinessMonitor(DriveSession(**asdict(monitor.session)))
    assert drive(restarted, t + 5 * MINUTE, 15 * MINUTE)[1] == [10]

  def test_night_uses_local_time(self):
    def at(hour_utc, longitude):
      return is_night(int(datetime.datetime(2026, 12, 25, hour_utc, tzinfo=datetime.UTC).timestamp() * 1000), longitude)

    los_angeles, tokyo = -118., 140.
    assert at(7, los_angeles) and not at(20, los_angeles)  # 11pm, noon
    assert at(15, tokyo) and not at(3, tokyo)  # midnight, noon


class TestDrowsinessSignals(OpenpilotTestCase):
  def test_eye_closure_share(self):
    monitor = DrowsinessMonitor()
    watch(monitor, 135)
    watch(monitor, 45, closed=True)
    msg = signals(monitor)
    assert msg.eyeClosureValid
    self.assertAlmostEqual(msg.eyeClosure, 0.25, places=3)

  def test_hidden_eyes_are_unavailable_not_alert(self):
    for hidden in ({'sunglasses': True}, {'face': False}):
      monitor = DrowsinessMonitor()
      watch(monitor, 180, closed=True, **hidden)
      msg = signals(monitor)
      assert msg.eyesObserved == 0
      assert not msg.eyeClosureValid

  def test_baseline_stays_at_the_start_of_the_drive(self):
    monitor = DrowsinessMonitor()
    watch(monitor, 599)
    assert not signals(monitor).eyeClosureBaselineValid
    watch(monitor, 1)
    watch(monitor, 180, closed=True)
    msg = signals(monitor)
    assert msg.eyeClosureBaselineValid
    assert msg.eyeClosureBaseline == 0
    assert msg.eyeClosure == 1

  def test_long_blinks(self):
    monitor = DrowsinessMonitor()
    for blink in (0.2, 0.6, 0.4, 1.5):
      watch(monitor, 2)
      watch(monitor, blink, closed=True)
    watch(monitor, 2)
    assert signals(monitor).longBlinkCount == 2

  def test_sleep_episodes_are_the_ones_without_an_alert(self):
    monitor = DrowsinessMonitor()
    for sleep in (0.2, 3., 8.):
      watch(monitor, 2)
      watch(monitor, sleep, asleep=True)
    watch(monitor, 2)
    assert signals(monitor).sleepEpisodeCount == 1


class TestSleepPosture(OpenpilotTestCase):
  UPRIGHT = 0.15
  HEAD_BACK = 0.46

  def setup_method(self):
    self.monitor = DrowsinessMonitor()
    self.drowsy_reminders = 0
    self.run_posture(90)

  def run_posture(self, seconds, pitch=UPRIGHT, blink=0.2, eyes=0.9, face=0.95, moving=True):
    """Returns when each alert level was first reached, in seconds."""
    d = log.DriverStateV2.new_message().leftDriverData
    d.faceProb, d.leftEyeProb, d.rightEyeProb = face, eyes, eyes
    d.leftBlinkProb = d.rightBlinkProb = blink
    reached = {}
    for i in range(round(seconds / DT_DMON)):
      self.drowsy_reminders += self.monitor.update_posture(d, pitch, moving)
      reached.setdefault(str(signals(self.monitor).sleepAlert), i * DT_DMON)
    return reached

  def asleep(self, seconds, **kwargs):
    return self.run_posture(seconds, **{'pitch': self.HEAD_BACK, 'blink': 0.72, 'eyes': 0.35, **kwargs})

  def level(self):
    return str(signals(self.monitor).sleepAlert)

  def test_warns_then_escalates(self):
    reached = self.asleep(60)
    self.assertAlmostEqual(reached['warning'], 8, delta=0.2)
    self.assertAlmostEqual(reached['critical'], 13, delta=0.3)
    assert self.level() == 'critical'

  def test_reacting_to_the_warning_prevents_the_alarm(self):
    self.asleep(9)
    assert self.level() == 'warning'
    assert 'critical' not in self.run_posture(30)
    assert self.level() == 'none'

  def test_alarm_continues_through_a_brief_glance(self):
    self.asleep(20)
    self.run_posture(1)
    assert self.level() == 'critical'
    self.run_posture(1.1)
    assert self.level() == 'none'

  def test_a_long_sleep_does_not_become_the_usual_posture(self):
    self.asleep(20 * MINUTE)
    assert self.level() == 'critical'

  def test_normal_driving_does_not_alert(self):
    for posture in ({'pitch': self.HEAD_BACK},  # looking up, eyes open
                    {'blink': 0.72},  # squinting, head level
                    {'eyes': 0.3, 'blink': 0.72}):  # eyes hidden, head level
      assert list(self.run_posture(60, **posture)) == ['none']

  def test_no_alert_when_stopped_or_without_a_face(self):
    assert list(self.asleep(60, moving=False)) == ['none']
    assert list(self.asleep(60, face=0.5)) == ['none']

  def test_short_spells_suggest_a_break_before_any_alarm(self):
    for _ in range(12):
      assert 'warning' not in self.asleep(4)
      self.run_posture(16)
    assert self.drowsy_reminders == 1

  def test_occasional_spells_do_not_suggest_a_break(self):
    for _ in range(20):
      self.asleep(2)
      self.run_posture(58)
    assert self.drowsy_reminders == 0

  def test_break_suggestion_repeats_only_after_a_while(self):
    for _ in range(3 * 20):
      self.asleep(4)
      self.run_posture(16)
    assert self.drowsy_reminders == 2


class TestEyesClosed(OpenpilotTestCase):
  OPEN = 0.3
  CLOSED = 0.8

  def setup_method(self):
    self.monitor = DrowsinessMonitor()

  def look(self, seconds, blink=OPEN, eyes=0.95, moving=True, sunglasses=0.):
    """Returns when each alert level was first reached, in seconds."""
    d = log.DriverStateV2.new_message().leftDriverData
    d.faceProb, d.leftEyeProb, d.rightEyeProb = 0.95, eyes, eyes
    d.leftBlinkProb = d.rightBlinkProb = blink
    d.sunglassesProb = sunglasses
    reached = {}
    for i in range(round(seconds / DT_DMON)):
      self.monitor.update_eyes_closed(d, moving)
      reached.setdefault(str(signals(self.monitor).sleepAlert), i * DT_DMON)
    return reached

  def check(self):
    return str(signals(self.monitor).eyesClosedCheck)

  def test_warns_then_escalates_with_the_head_upright(self):
    self.look(90)
    reached = self.look(20, blink=self.CLOSED)
    self.assertAlmostEqual(reached['warning'], 4.5, delta=0.1)
    self.assertAlmostEqual(reached['critical'], 9.5, delta=0.2)

  def test_opening_the_eyes_ends_the_alarm(self):
    self.look(90)
    self.look(20, blink=self.CLOSED)
    assert list(self.look(30))[-1] == 'none'

  def test_normal_blinks_do_not_keep_the_alarm_going(self):
    self.look(90)
    self.look(20, blink=self.CLOSED)
    for _ in range(2):
      self.look(1.2)
      self.look(0.2, blink=self.CLOSED)
    assert str(signals(self.monitor).sleepAlert) == 'none'

  def test_blinks_and_glances_down_do_not_alert(self):
    self.look(90)
    for _ in range(20):
      assert list(self.look(3, blink=self.CLOSED)) == ['none']
      self.look(2)

  def test_needs_time_to_learn_the_open_eyes(self):
    self.look(50)
    assert self.check() == 'learning'
    assert list(self.look(5, blink=self.CLOSED)) == ['none']
    self.look(10)
    assert self.check() == 'ready'

  def test_open_eyes_that_score_high_in_the_dark_do_not_alert(self):
    assert list(self.look(5 * MINUTE, blink=0.7)) == ['none']
    assert self.check() == 'unavailable'
    assert list(self.look(20, blink=0.85)) == ['none']

  def test_follows_the_light(self):
    self.look(10 * MINUTE, blink=0.7)
    self.look(5 * MINUTE)
    assert self.check() == 'ready'
    assert 'warning' in self.look(10, blink=self.CLOSED)

  def test_no_alert_when_stopped_or_the_eyes_are_hidden(self):
    self.look(90)
    for hidden in ({'moving': False}, {'eyes': 0.3}, {'sunglasses': 1.}):
      assert list(self.look(20, blink=self.CLOSED, **hidden)) == ['none']
