import time

from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import log, messaging
from opendbc.car.structs import car
from openpilot.selfdrive.selfdrived.events import ET, EventName
from openpilot.selfdrive.selfdrived.selfdrived import SelfdriveD

AlertLevel = log.DriverMonitoringState.AlertLevel


def break_reminder():
  msg = messaging.new_message('drowsinessState', valid=True)
  msg.drowsinessState.breakReminder = True
  msg.drowsinessState.driveTime = 2 * 60 * 60 + 5 * 60
  return msg


def driver_monitoring(level):
  msg = messaging.new_message('driverMonitoringState', valid=True)
  msg.driverMonitoringState.alertLevel = level
  return msg


def stopped_process(name):
  msg = messaging.new_message('managerState', valid=True)
  process = msg.managerState.init('processes', 1)[0]
  process.name = name
  process.shouldBeRunning = True
  return msg


class TestBreakReminder(OpenpilotTestCase):
  def setup_method(self):
    self.selfdrived = SelfdriveD(car.CarParams.new_message())
    self.selfdrived.initialized = True
    self.CS = car.CarState.new_message()
    self.step()  # some checks are skipped on the first frame

  def step(self, *msgs):
    self.selfdrived.sm.update_msgs(time.monotonic(), [m.as_reader() for m in msgs])
    self.selfdrived.update_events(self.CS)
    self.selfdrived.update_alerts(self.CS)
    return self.selfdrived.AM.current_alert

  def test_reminder_is_shown(self):
    assert self.step(break_reminder()).alert_text_2 == "Driving for 2 h 5 min"

  def test_reminder_only_informs(self):
    self.step(break_reminder())
    event = next(e for e in self.selfdrived.events.to_msg() if e.name == EventName.breakReminder)
    assert event.to_dict() == {**log.OnroadEvent.new_message().to_dict(), 'name': 'breakReminder', ET.PERMANENT: True}

  def test_driver_monitoring_alerts_come_first(self):
    for level in (AlertLevel.one, AlertLevel.two, AlertLevel.three):
      alert = self.step(break_reminder(), driver_monitoring(level))
      assert alert.alert_type.startswith("driver")

  def test_losing_drowsinessd_does_not_affect_driving(self):
    self.step(stopped_process('drowsinessd'))
    assert EventName.processNotRunning not in self.selfdrived.events.names
    self.step(stopped_process('dmonitoringd'))
    assert EventName.processNotRunning in self.selfdrived.events.names

  def test_missing_or_invalid_messages_do_not_affect_driving(self):
    sm = self.selfdrived.sm
    invalid = break_reminder()
    invalid.valid = False
    self.step(invalid)
    assert not sm.valid['drowsinessState']
    assert sm.all_valid(['drowsinessState'])
    assert sm.all_freq_ok(['drowsinessState'])
    sm.alive['drowsinessState'] = False
    assert sm.all_alive(['drowsinessState'])
