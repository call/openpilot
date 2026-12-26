from dataclasses import dataclass

import numpy as np

from openpilot.cereal import custom
from openpilot.common.realtime import DT_DMON
from openpilot.selfdrive.monitoring.policy import DRIVER_MONITOR_SETTINGS

DM_SETTINGS = DRIVER_MONITOR_SETTINGS()
SleepAlert = custom.DrowsinessState.SleepAlert

DRIVE_LIMIT_DAY = 2 * 60 * 60.
DRIVE_LIMIT_NIGHT = 90 * 60.
REMINDER_INTERVAL = 30 * 60.
REST_TIME = 15 * 60.  # not driving for this long counts as a break
MAX_DRIVING_GAP = 1.  # longer gaps between updates are stops, not driving

# local solar time, about 10pm to 6am on the clock during daylight saving time
NIGHT_START_HOUR = 21.
NIGHT_END_HOUR = 5.

EYE_WINDOW = 3 * 60.
MIN_EYES_OBSERVED = 0.5
BASELINE_TIME = 10 * 60.
MIN_EPISODE_TIME = 0.5

# Head tipped back with the eyes nearly closed. Driver monitoring misses this: the eyes are too hard to see
# for its blink check, and looking up never counts as distracted.
SLEEP_POSTURE_BLINK = 0.5
SLEEP_POSTURE_HEAD_BACK = 0.17  # rad above the driver's usual pitch
SLEEP_POSTURE_WINDOW = 10.
SLEEP_POSTURE_FRACTION = 0.8
SLEEP_POSTURE_ESCALATE_TIME = 5.  # an awake driver has reacted to the warning by now
SLEEP_POSTURE_CLEAR_TIME = 2.
USUAL_PITCH_MIN_TIME = 60.

# The same posture in short spells is an early sign of drowsiness
DROWSY_WINDOW = 5 * 60.
DROWSY_FRACTION = 0.08
DROWSY_REMINDER_INTERVAL = 15 * 60.


def is_night(unix_ms: int, longitude: float) -> bool:
  # the device clock is UTC, and longitude gives local time without a timezone database
  hour = (unix_ms / (60 * 60 * 1000) + longitude / 15) % 24
  return hour >= NIGHT_START_HOUR or hour < NIGHT_END_HOUR


@dataclass
class DriveSession:
  """Everything since the last break. Saved so that a fuel stop does not restart the timer."""
  drive_time: float = 0.
  last_driving_t: float | None = None
  reminded_at: float | None = None  # drive_time of the last reminder
  baseline_seen: int = 0
  baseline_closed: int = 0
  long_blinks: int = 0
  sleep_episodes: int = 0
  pitch_sum: float = 0.
  pitch_count: int = 0


class EpisodeCounter:
  def __init__(self, max_time: float = float('inf')):
    self.max_time = max_time
    self.frames = 0

  def update(self, active: bool) -> bool:
    """Returns True on the frame that ends an episode of a countable length."""
    if active:
      self.frames += 1
      return False
    duration = self.frames * DT_DMON
    self.frames = 0
    return MIN_EPISODE_TIME <= duration < self.max_time


class SleepPostureAlert:
  """Warns once, then escalates until the driver has looked normal for a moment."""

  def __init__(self):
    self.matches = np.zeros(int(SLEEP_POSTURE_WINDOW / DT_DMON), dtype=bool)
    self.frame = 0
    self.active_frames = 0
    self.clear_frames = 0

  def update(self, match: bool) -> None:
    self.matches[self.frame % len(self.matches)] = match
    self.frame += 1

    if self.active_frames:
      self.active_frames += 1
      self.clear_frames = 0 if match else self.clear_frames + 1
      if self.clear_frames * DT_DMON >= SLEEP_POSTURE_CLEAR_TIME:
        self.__init__()
    elif np.count_nonzero(self.matches) >= SLEEP_POSTURE_FRACTION * len(self.matches):
      self.active_frames = 1
      self.clear_frames = 0

  @property
  def level(self):
    if not self.active_frames:
      return SleepAlert.none
    return SleepAlert.critical if self.active_frames * DT_DMON > SLEEP_POSTURE_ESCALATE_TIME else SleepAlert.warning


class DrowsinessMonitor:
  """Suggests breaks from driving time, alerts on a sleeping posture, and logs drowsiness signals."""

  def __init__(self, session: DriveSession | None = None):
    self.session = session or DriveSession()
    self._reset_eyes()

  def _reset_eyes(self):
    self.sleep_posture = SleepPostureAlert()
    window = int(EYE_WINDOW / DT_DMON)
    self.seen = np.zeros(window, dtype=bool)
    self.closed = np.zeros(window, dtype=bool)
    self.frame = 0
    self.posture_matches = np.zeros(int(DROWSY_WINDOW / DT_DMON), dtype=bool)
    self.posture_frame = 0
    self.next_drowsy_reminder_frame = 0
    self.long_blink = EpisodeCounter()
    # anything longer already gets a driver monitoring alert
    self.sleep_episode = EpisodeCounter(max_time=DM_SETTINGS._VISION_POLICY_ALERT_1_TIMEOUT)

  def update_drive_time(self, t: float, driving: bool, night: bool) -> bool:
    """Returns True when it is time to suggest a break. t is in seconds since boot."""
    s = self.session
    if s.last_driving_t is not None and t - s.last_driving_t >= REST_TIME:
      s = self.session = DriveSession()
      self._reset_eyes()

    if not driving:
      return False

    if s.last_driving_t is not None and t - s.last_driving_t <= MAX_DRIVING_GAP:
      s.drive_time += t - s.last_driving_t
    s.last_driving_t = t

    limit = DRIVE_LIMIT_NIGHT if night else DRIVE_LIMIT_DAY
    remind = s.drive_time >= limit and (s.reminded_at is None or s.drive_time - s.reminded_at >= REMINDER_INTERVAL)
    if remind:
      s.reminded_at = s.drive_time
    return remind

  def update_eyes(self, driver_data) -> None:
    face = driver_data.faceProb > DM_SETTINGS._FACE_THRESHOLD
    seen = face and min(driver_data.leftEyeProb, driver_data.rightEyeProb) > DM_SETTINGS._EYE_THRESHOLD and \
           driver_data.sunglassesProb < DM_SETTINGS._SG_THRESHOLD
    closed = seen and (driver_data.leftBlinkProb + driver_data.rightBlinkProb) / 2 > DM_SETTINGS._BLINK_THRESHOLD

    i = self.frame % len(self.seen)
    self.seen[i], self.closed[i] = seen, closed
    self.frame += 1

    s = self.session
    if seen and not self.baseline_complete:
      s.baseline_seen += 1
      s.baseline_closed += closed
    s.long_blinks += self.long_blink.update(closed)
    s.sleep_episodes += self.sleep_episode.update(face and driver_data.sleepProb > DM_SETTINGS._SLEEP_THRESH)

  def clear_sleep_alert(self) -> None:
    self.sleep_posture = SleepPostureAlert()

  def update_posture(self, driver_data, pitch: float, moving: bool) -> bool:
    """Returns True when the driver shows early signs of drowsiness and a break should be suggested."""
    if not moving:
      self.clear_sleep_alert()
      return False

    s = self.session
    face = driver_data.faceProb > DM_SETTINGS._FACE_THRESHOLD
    eyes_visible = min(driver_data.leftEyeProb, driver_data.rightEyeProb) > DM_SETTINGS._EYE_THRESHOLD
    if face and eyes_visible:
      s.pitch_sum += pitch
      s.pitch_count += 1

    usual_pitch_known = s.pitch_count * DT_DMON >= USUAL_PITCH_MIN_TIME
    match = face and not eyes_visible and usual_pitch_known and \
            (driver_data.leftBlinkProb + driver_data.rightBlinkProb) / 2 > SLEEP_POSTURE_BLINK and \
            pitch - s.pitch_sum / s.pitch_count > SLEEP_POSTURE_HEAD_BACK
    self.sleep_posture.update(match)

    self.posture_matches[self.posture_frame % len(self.posture_matches)] = match
    self.posture_frame += 1
    remind = self.drowsy_fraction >= DROWSY_FRACTION and self.posture_frame >= self.next_drowsy_reminder_frame
    if remind:
      self.next_drowsy_reminder_frame = self.posture_frame + int(DROWSY_REMINDER_INTERVAL / DT_DMON)
    return remind

  @property
  def drowsy_fraction(self) -> float:
    return int(np.count_nonzero(self.posture_matches)) / len(self.posture_matches)

  @property
  def baseline_complete(self) -> bool:
    return self.session.baseline_seen >= int(BASELINE_TIME / DT_DMON)

  def fill_msg(self, msg) -> None:
    s = self.session
    seen = int(np.count_nonzero(self.seen))
    msg.driveTime = s.drive_time
    msg.sleepAlert = self.sleep_posture.level
    msg.drowsyFraction = self.drowsy_fraction
    msg.eyesObserved = seen / len(self.seen)
    msg.eyeClosureValid = msg.eyesObserved >= MIN_EYES_OBSERVED
    msg.eyeClosure = int(np.count_nonzero(self.closed)) / max(seen, 1)
    msg.eyeClosureBaseline = s.baseline_closed / max(s.baseline_seen, 1)
    msg.eyeClosureBaselineValid = self.baseline_complete
    msg.longBlinkCount = s.long_blinks
    msg.sleepEpisodeCount = s.sleep_episodes
