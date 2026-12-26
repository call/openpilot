from dataclasses import dataclass

import numpy as np

from openpilot.common.realtime import DT_DMON
from openpilot.selfdrive.monitoring.policy import DRIVER_MONITOR_SETTINGS

DM_SETTINGS = DRIVER_MONITOR_SETTINGS()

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


class DrowsinessMonitor:
  """Suggests breaks from driving time, and logs drowsiness signals. The signals never trigger an alert."""

  def __init__(self, session: DriveSession | None = None):
    self.session = session or DriveSession()
    self._reset_eyes()

  def _reset_eyes(self):
    window = int(EYE_WINDOW / DT_DMON)
    self.seen = np.zeros(window, dtype=bool)
    self.closed = np.zeros(window, dtype=bool)
    self.frame = 0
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

  @property
  def baseline_complete(self) -> bool:
    return self.session.baseline_seen >= int(BASELINE_TIME / DT_DMON)

  def fill_msg(self, msg) -> None:
    s = self.session
    seen = int(np.count_nonzero(self.seen))
    msg.driveTime = s.drive_time
    msg.eyesObserved = seen / len(self.seen)
    msg.eyeClosureValid = msg.eyesObserved >= MIN_EYES_OBSERVED
    msg.eyeClosure = int(np.count_nonzero(self.closed)) / max(seen, 1)
    msg.eyeClosureBaseline = s.baseline_closed / max(s.baseline_seen, 1)
    msg.eyeClosureBaselineValid = self.baseline_complete
    msg.longBlinkCount = s.long_blinks
    msg.sleepEpisodeCount = s.sleep_episodes
