import logging
import os
import sqlite3
from datetime import datetime, timezone

import config
from calendar_client import CalendarEvent

log = logging.getLogger(__name__)

CREATE_SCHEDULED = """
CREATE TABLE IF NOT EXISTS scheduled_alarms (
    event_id TEXT PRIMARY KEY,
    calendar_id TEXT NOT NULL,
    title TEXT NOT NULL,
    start_dt TEXT NOT NULL,
    alarm_fire_dt TEXT NOT NULL,
    systemd_unit_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

CREATE_HISTORY = """
CREATE TABLE IF NOT EXISTS alarm_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    title TEXT,
    action TEXT NOT NULL,
    snooze_minutes INTEGER,
    start_dt TEXT,
    actioned_at TEXT NOT NULL
);
"""


class StateDB:
    def __init__(self):
        os.makedirs(os.path.dirname(config.STATE_DB_PATH), exist_ok=True)
        self._path = config.STATE_DB_PATH
        with sqlite3.connect(self._path) as conn:
            conn.execute(CREATE_SCHEDULED)
            conn.execute(CREATE_HISTORY)
            conn.commit()
        self._migrate()
        log.debug(f"StateDB initialised at {self._path}")

    def _migrate(self) -> None:
        """Add columns introduced after initial schema without dropping existing data."""
        with sqlite3.connect(self._path) as conn:
            for col, typedef in [("start_dt", "TEXT"), ("title", "TEXT")]:
                try:
                    conn.execute(f"ALTER TABLE alarm_history ADD COLUMN {col} {typedef}")
                    conn.commit()
                    log.debug(f"Migrated alarm_history: added {col} column")
                except sqlite3.OperationalError:
                    pass  # Column already exists

    def is_scheduled(self, event_id: str) -> bool:
        with sqlite3.connect(self._path) as conn:
            row = conn.execute(
                "SELECT 1 FROM scheduled_alarms WHERE event_id = ?", (event_id,)
            ).fetchone()
        return row is not None

    def add_alarm(self, event: CalendarEvent, alarm_fire_dt: datetime, unit_name: str) -> None:
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                """INSERT OR IGNORE INTO scheduled_alarms
                   (event_id, calendar_id, title, start_dt, alarm_fire_dt,
                    systemd_unit_name, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.event_id,
                    event.calendar_id,
                    event.title,
                    event.start_dt.isoformat(),
                    alarm_fire_dt.isoformat(),
                    unit_name,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def remove_alarm(self, event_id: str) -> None:
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                "DELETE FROM scheduled_alarms WHERE event_id = ?", (event_id,)
            )
            conn.commit()

    def get_all_scheduled(self) -> list[dict]:
        with sqlite3.connect(self._path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM scheduled_alarms").fetchall()
        return [dict(row) for row in rows]

    def unsuppress(self, event_id: str) -> None:
        """Remove a 'cancelled' history record so the daemon will reschedule the event."""
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                "DELETE FROM alarm_history WHERE event_id = ? AND action = 'cancelled'",
                (event_id,)
            )
            conn.commit()

    def is_suppressed(self, event_id: str) -> bool:
        """Returns True if this event was explicitly cancelled from the manager."""
        with sqlite3.connect(self._path) as conn:
            row = conn.execute(
                "SELECT 1 FROM alarm_history WHERE event_id = ? AND action = 'cancelled'",
                (event_id,)
            ).fetchone()
        return row is not None

    def log_action(
        self,
        event_id: str,
        action: str,
        snooze_minutes: int = None,
        start_dt: datetime = None,
        title: str = None,
    ) -> None:
        with sqlite3.connect(self._path) as conn:
            conn.execute(
                """INSERT INTO alarm_history
                   (event_id, title, action, snooze_minutes, start_dt, actioned_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    title,
                    action,
                    snooze_minutes,
                    start_dt.isoformat() if start_dt else None,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
