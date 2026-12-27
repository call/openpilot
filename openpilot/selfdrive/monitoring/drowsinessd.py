#!/usr/bin/env python3
import json
import os
from dataclasses import asdict

import openpilot.cereal.messaging as messaging
from opendbc.car.structs import car
from openpilot.common.gps import get_gps_location_service
from openpilot.common.hardware.hw import Paths
from openpilot.common.params import Params
from openpilot.selfdrive.monitoring.drowsiness import DM_SETTINGS, DriveSession, DrowsinessMonitor, is_night

PUBLISH_INTERVAL = 1.
SAVE_INTERVAL = 60.
PREVIEW_CHECK_FRAMES = 20

# The prebuilt programs in this release only know their original params and services. The session is kept in
# shared memory, which a reboot clears, and loggerd gets a copy of each message on a service it already logs.
SESSION_PATH = os.path.join(Paths.shm_path(), f"drowsiness_session{os.environ.get('OPENPILOT_PREFIX', '')}.json")
LOG_SERVICE = 'customReservedRawData0'


def load_session() -> DriveSession | None:
  if not os.path.exists(SESSION_PATH):
    return None
  with open(SESSION_PATH) as f:
    return DriveSession(**json.load(f))


def save_session(session: DriveSession) -> None:
  tmp = SESSION_PATH + '.tmp'
  with open(tmp, 'w') as f:
    json.dump(asdict(session), f)
  os.replace(tmp, SESSION_PATH)


def main():
  params = Params()
  gps_service = get_gps_location_service(params)
  pm = messaging.PubMaster(['drowsinessState', LOG_SERVICE])
  sm = messaging.SubMaster(['driverStateV2', 'driverMonitoringState', 'carState', gps_service], poll='driverStateV2')

  # the driver camera preview is a parked test: alerts act as if the car were moving, and the drive is not affected
  preview = params.get_bool("IsDriverViewEnabled")
  monitor = DrowsinessMonitor(None if preview else load_session())
  night = False
  remind = drowsy = False
  last_publish_t = last_save_t = 0.
  last_level = monitor.sleep_alert

  while True:
    # returns after a timeout without driverStateV2, so the break timer works without the camera
    sm.update()

    gps = sm[gps_service]
    if sm.updated[gps_service] and gps.hasFix:
      night = is_night(gps.unixTimestampMillis, gps.longitude)

    if sm.updated['driverStateV2'] and sm['driverStateV2'].frameId % PREVIEW_CHECK_FRAMES == 0:
      was_preview, preview = preview, params.get_bool("IsDriverViewEnabled")
      if preview != was_preview:
        monitor = DrowsinessMonitor(None if preview else load_session())

    clock = 'driverStateV2' if preview else 'carState'
    if not sm.updated[clock]:
      continue
    t = sm.logMonoTime[clock] / 1e9
    driving = preview or sm['carState'].gearShifter != car.CarState.GearShifter.park
    moving = preview or sm['carState'].vEgo > DM_SETTINGS._ALERT_MIN_SPEED
    if not preview:
      remind |= monitor.update_drive_time(t, driving, night)

    if driving and sm.updated['driverStateV2']:
      ds = sm['driverStateV2']
      dm = sm['driverMonitoringState']
      driver_data = ds.rightDriverData if dm.isRHD else ds.leftDriverData
      monitor.update_eyes(driver_data)
      monitor.update_eyes_closed(driver_data, moving)
      drowsy |= monitor.update_posture(driver_data, dm.visionPolicyState.pose.pitch, moving)

    # without new camera scores, an active alarm could never end
    if not driving or not sm.alive['driverStateV2']:
      monitor.clear_sleep_alert()

    level = monitor.sleep_alert
    if t - last_publish_t >= PUBLISH_INTERVAL or level != last_level:
      msg = messaging.new_message('drowsinessState', valid=True)
      monitor.fill_msg(msg.drowsinessState)
      msg.drowsinessState.night = night
      msg.drowsinessState.breakReminder = remind
      msg.drowsinessState.drowsyReminder = drowsy
      dat = msg.to_bytes()
      pm.send('drowsinessState', dat)
      pm.send(LOG_SERVICE, dat)
      remind = drowsy = False
      last_publish_t = t
      last_level = level

    if not preview and t - last_save_t >= SAVE_INTERVAL:
      save_session(monitor.session)
      last_save_t = t


if __name__ == "__main__":
  main()
