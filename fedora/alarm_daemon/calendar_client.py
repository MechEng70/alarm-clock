import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from dateutil import parser as dtparser
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import config

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]


@dataclass
class CalendarEvent:
    event_id: str
    calendar_id: str
    title: str
    start_dt: datetime   # always timezone-aware
    end_dt: datetime     # always timezone-aware
    location: str
    description: str


class CalendarClient:
    def __init__(self):
        self._service = self._authenticate()

    def _authenticate(self):
        creds = None

        if config.GOOGLE_TOKEN_PATH and __import__("os").path.exists(config.GOOGLE_TOKEN_PATH):
            creds = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN_PATH, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    config.GOOGLE_CREDENTIALS_PATH, SCOPES
                )
                creds = flow.run_local_server(port=0)
            with open(config.GOOGLE_TOKEN_PATH, "w") as f:
                f.write(creds.to_json())

        return build("calendar", "v3", credentials=creds)

    def get_upcoming_events(
        self,
        lookahead_minutes: int = 120,
        time_min: datetime = None,
    ) -> list[CalendarEvent]:
        base = time_min if time_min is not None else datetime.now(timezone.utc)
        time_min = base.isoformat()
        time_max = (base + timedelta(minutes=lookahead_minutes)).isoformat()

        events: list[CalendarEvent] = []

        for calendar_id in config.CALENDAR_IDS:
            try:
                result = self._service.events().list(
                    calendarId=calendar_id,
                    timeMin=time_min,
                    timeMax=time_max,
                    singleEvents=True,
                    orderBy="startTime",
                ).execute()

                for item in result.get("items", []):
                    event = self._normalize(item, calendar_id)
                    if event is not None:
                        events.append(event)

            except Exception as e:
                log.error(f"Failed to fetch events from {calendar_id}: {e}")

        events.sort(key=lambda e: e.start_dt)
        return events

    def _normalize(self, item: dict, calendar_id: str) -> CalendarEvent | None:
        start = item.get("start", {})
        end = item.get("end", {})

        if "dateTime" not in start:
            log.debug(f"Skipping all-day event: {item.get('summary', 'Untitled Event')}")
            return None

        try:
            start_dt = dtparser.isoparse(start["dateTime"])
            end_dt = dtparser.isoparse(end.get("dateTime", start["dateTime"]))
        except Exception as e:
            log.warning(f"Could not parse datetime for event {item.get('id')}: {e}")
            return None

        return CalendarEvent(
            event_id=item["id"],
            calendar_id=calendar_id,
            title=item.get("summary", "Untitled Event"),
            start_dt=start_dt,
            end_dt=end_dt,
            location=item.get("location", ""),
            description=item.get("description", ""),
        )
