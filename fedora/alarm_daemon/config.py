from pathlib import Path
from dotenv import load_dotenv
import os

# Locate .env relative to this file so it works regardless of CWD
_FEDORA_ROOT = Path(__file__).parent.parent
load_dotenv(_FEDORA_ROOT / ".env")

def _abs(rel: str) -> str:
    """Resolve a path relative to fedora/ root if it isn't already absolute."""
    p = Path(rel)
    return str(p if p.is_absolute() else _FEDORA_ROOT / p)

GOOGLE_CREDENTIALS_PATH = _abs(os.getenv("GOOGLE_CREDENTIALS_PATH",
                                          "credentials/credentials.json"))
GOOGLE_TOKEN_PATH       = _abs(os.getenv("GOOGLE_TOKEN_PATH",
                                          "credentials/token.json"))
ALARM_LEAD_TIME_MINUTES = int(os.getenv("ALARM_LEAD_TIME_MINUTES", "10"))
SNOOZE_OPTIONS_MINUTES  = [
    int(x) for x in os.getenv("SNOOZE_OPTIONS_MINUTES", "5,10,15,20").split(",")
]
ALARM_SOUND_PATH              = _abs(os.getenv("ALARM_SOUND_PATH", "sounds/alarm.ogg"))
CALENDAR_POLL_INTERVAL_SECONDS = int(os.getenv("CALENDAR_POLL_INTERVAL_SECONDS", "300"))
LOG_LEVEL    = os.getenv("LOG_LEVEL", "INFO")
STATE_DB_PATH = os.path.expanduser("~/.local/share/calendar-alarm/state.db")
LOG_PATH      = os.path.expanduser("~/.local/share/calendar-alarm/daemon.log")

CALENDAR_IDS = [
    "jason@medtechcto.com",
    "jason.glithero@gmail.com",
    # "TEAMS_CALENDAR_ID@group.calendar.google.com",
    # "MEDHIVE_CALENDAR_ID@group.calendar.google.com",
]
