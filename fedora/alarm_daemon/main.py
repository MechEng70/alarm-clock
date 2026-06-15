import logging
import os
import signal
import sys
import time
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler

import config
from alarm_scheduler import AlarmScheduler
from calendar_client import CalendarClient, CalendarEvent
from state_db import StateDB

os.makedirs(os.path.dirname(config.LOG_PATH), exist_ok=True)

_handler = RotatingFileHandler(
    config.LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3
)
_console = logging.StreamHandler(sys.stdout)
logging.basicConfig(
    handlers=[_handler, _console],
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger(__name__)


def handle_shutdown(signum, frame):
    log.info("Shutdown signal received — exiting cleanly (active timers preserved).")
    raise SystemExit(0)


signal.signal(signal.SIGTERM, handle_shutdown)
signal.signal(signal.SIGINT, handle_shutdown)


def _reconstruct_event(record: dict) -> CalendarEvent:
    return CalendarEvent(
        event_id=record["event_id"],
        calendar_id=record["calendar_id"],
        title=record["title"],
        start_dt=datetime.fromisoformat(record["start_dt"]),
        end_dt=datetime.fromisoformat(record["start_dt"]),  # end_dt not stored; use start as placeholder
        location="",
        description="",
    )


def reconcile(db: StateDB, scheduler: AlarmScheduler) -> None:
    active_units = scheduler.list_active_alarm_units()
    log.info(f"Startup reconciliation: {len(active_units)} active alarm unit(s) found.")

    for record in db.get_all_scheduled():
        if record["systemd_unit_name"] not in active_units:
            event_start = datetime.fromisoformat(record["start_dt"])
            if event_start > datetime.now(timezone.utc):
                log.info(f"Rescheduling stale record: {record['title']}")
                event = _reconstruct_event(record)
                unit_name = scheduler.schedule_alarm(event, config.ALARM_LEAD_TIME_MINUTES)
                if unit_name:
                    db.remove_alarm(record["event_id"])
                    alarm_fire_dt = event_start - timedelta(minutes=config.ALARM_LEAD_TIME_MINUTES)
                    db.add_alarm(event, alarm_fire_dt, unit_name)
                else:
                    log.warning(f"Could not reschedule: {record['title']}")
            else:
                log.info(f"Removing expired stale record: {record['title']}")
                db.remove_alarm(record["event_id"])


def poll(db: StateDB, client: CalendarClient, scheduler: AlarmScheduler) -> None:
    lookahead = config.ALARM_LEAD_TIME_MINUTES + 30
    try:
        events = client.get_upcoming_events(lookahead_minutes=lookahead)
        log.info(f"Poll: {len(events)} event(s) in the next {lookahead} minutes.")

        for event in events:
            if not db.is_scheduled(event.event_id) and not db.is_suppressed(event.event_id):
                alarm_fire_dt = event.start_dt - timedelta(minutes=config.ALARM_LEAD_TIME_MINUTES)
                unit_name = scheduler.schedule_alarm(event, config.ALARM_LEAD_TIME_MINUTES)
                if unit_name:
                    db.add_alarm(event, alarm_fire_dt, unit_name)
                    log.info(f"Scheduled alarm: '{event.title}' fires at {alarm_fire_dt.astimezone().strftime('%H:%M')}")

        for record in db.get_all_scheduled():
            start = datetime.fromisoformat(record["start_dt"])
            if start < datetime.now(timezone.utc):
                log.info(f"Cleaning up past alarm: {record['title']}")
                db.remove_alarm(record["event_id"])

    except Exception:
        log.error("Poll cycle error", exc_info=True)


def main() -> None:
    log.info("Calendar alarm daemon starting.")
    db = StateDB()
    client = CalendarClient()
    scheduler = AlarmScheduler()

    reconcile(db, scheduler)

    log.info(f"Entering poll loop (interval: {config.CALENDAR_POLL_INTERVAL_SECONDS}s).")
    while True:
        poll(db, client, scheduler)
        time.sleep(config.CALENDAR_POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
