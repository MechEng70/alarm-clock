import hashlib
import json
import logging
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config
from calendar_client import CalendarEvent

log = logging.getLogger(__name__)

REPO_ROOT = Path("/home/jason/Documents/git/alarm-clock")
VENV_PYTHON = str(REPO_ROOT / "fedora/venv/bin/python")
POPUP_SCRIPT = str(REPO_ROOT / "fedora/alarm_popup/popup.py")
SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"


def make_unit_name(event_id: str) -> str:
    h = hashlib.sha256(event_id.encode()).hexdigest()[:12]
    return f"calendar-alarm-{h}.service"


class AlarmScheduler:
    def schedule_alarm(self, event: CalendarEvent, lead_time_minutes: int) -> str | None:
        alarm_fire_dt = event.start_dt - timedelta(minutes=lead_time_minutes)

        if alarm_fire_dt <= datetime.now(timezone.utc):
            log.warning(
                f"Alarm fire time is in the past, skipping: {event.title} "
                f"(would fire at {alarm_fire_dt.isoformat()})"
            )
            return None

        local_dt = alarm_fire_dt.astimezone()
        timestamp_str = local_dt.strftime("%Y-%m-%d %H:%M:%S")
        unit_name = make_unit_name(event.event_id)
        unit_base = unit_name.replace(".service", "")

        # Stop any existing timer with this name before scheduling
        subprocess.run(
            [SYSTEMCTL, "--user", "stop", f"{unit_base}.timer"],
            capture_output=True,
        )

        cmd = [
            SYSTEMD_RUN, "--user",
            f"--on-calendar={timestamp_str}",
            f"--unit={unit_base}",
            "--",
            VENV_PYTHON,
            POPUP_SCRIPT,
            "--event-id", event.event_id,
            "--title", event.title,
            "--start-time", event.start_dt.astimezone().strftime("%-I:%M %p"),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            log.error(f"systemd-run failed for '{event.title}': {result.stderr.strip()}")
            return None

        log.debug(f"Scheduled unit {unit_name} at {timestamp_str}")
        return unit_name

    def cancel_alarm(self, unit_name: str) -> None:
        timer_name = unit_name.replace(".service", ".timer")
        subprocess.run(
            [SYSTEMCTL, "--user", "stop", timer_name],
            capture_output=True,
        )
        log.debug(f"Cancelled unit {timer_name}")

    def list_active_alarm_units(self) -> list[str]:
        result = subprocess.run(
            [SYSTEMCTL, "--user", "list-timers", "--output=json", "--no-pager"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            log.error(f"list-timers failed: {result.stderr.strip()}")
            return []

        try:
            timers = json.loads(result.stdout)
        except json.JSONDecodeError:
            log.error("Could not parse list-timers JSON output")
            return []

        return [
            t["unit"].replace(".timer", ".service")
            for t in timers
            if t.get("unit", "").startswith("calendar-alarm-")
        ]
