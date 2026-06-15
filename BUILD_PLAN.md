# Fedora Calendar Alarm Daemon: Claude Code Build Plan

## How to use this document

Open `~/Documents/git/alarm-clock/` in VS Code, launch Claude Code, and paste
the following as your opening message before any coding begins:

> "I am building a Python-based calendar alarm daemon for Fedora Linux with
> COSMIC desktop. The full project context is in CLAUDE.md at the repo root.
> The detailed build plan is in BUILD_PLAN.md. Read both files completely
> before writing any code. Ask me to confirm before moving between phases."

---

## Repository structure to create

```
alarm-clock/
├── CLAUDE.md                        # already exists
├── BUILD_PLAN.md                    # this file
├── android/                         # empty for now
└── fedora/
    ├── alarm_daemon/
    │   ├── __init__.py
    │   ├── main.py
    │   ├── calendar_client.py
    │   ├── alarm_scheduler.py
    │   ├── state_db.py
    │   └── config.py
    ├── alarm_popup/
    │   ├── __init__.py
    │   └── popup.py
    ├── sounds/
    │   └── alarm.ogg
    ├── systemd/
    │   └── calendar-alarm.service
    ├── scripts/
    │   └── install.sh
    ├── credentials/
    │   └── .gitkeep
    ├── .env.example
    ├── .gitignore
    └── requirements.txt
```

---

## Phase 1: Project scaffold and dependencies

### Tasks

1. Create the full directory and file structure above. All `__init__.py` files
   are empty. `credentials/.gitkeep` is empty.

2. Create `.gitignore` at `fedora/` level:
```
credentials/
.env
*.pyc
__pycache__/
venv/
state.db
*.log
```

3. Create `requirements.txt`:
```
google-auth>=2.0.0
google-auth-oauthlib>=1.0.0
google-api-python-client>=2.0.0
python-dotenv>=1.0.0
PyGObject>=3.44.0
```

4. Create `.env.example`:
```
GOOGLE_CREDENTIALS_PATH=./credentials/credentials.json
GOOGLE_TOKEN_PATH=./credentials/token.json
ALARM_LEAD_TIME_MINUTES=10
SNOOZE_OPTIONS_MINUTES=5,10,15,20
ALARM_SOUND_PATH=./sounds/alarm.ogg
CALENDAR_POLL_INTERVAL_SECONDS=300
LOG_LEVEL=INFO
```

5. Create `config.py`:
```python
from dotenv import load_dotenv
import os

load_dotenv()

GOOGLE_CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH",
                                     "./credentials/credentials.json")
GOOGLE_TOKEN_PATH = os.getenv("GOOGLE_TOKEN_PATH",
                               "./credentials/token.json")
ALARM_LEAD_TIME_MINUTES = int(os.getenv("ALARM_LEAD_TIME_MINUTES", "10"))
SNOOZE_OPTIONS_MINUTES = [
    int(x) for x in os.getenv("SNOOZE_OPTIONS_MINUTES", "5,10,15,20").split(",")
]
ALARM_SOUND_PATH = os.getenv("ALARM_SOUND_PATH", "./sounds/alarm.ogg")
CALENDAR_POLL_INTERVAL_SECONDS = int(
    os.getenv("CALENDAR_POLL_INTERVAL_SECONDS", "300")
)
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
STATE_DB_PATH = os.path.expanduser("~/.local/share/calendar-alarm/state.db")
LOG_PATH = os.path.expanduser("~/.local/share/calendar-alarm/daemon.log")

# Calendar IDs to poll. The GAS-created Teams and MedHive IDs must be
# confirmed from Google Calendar settings and added here.
CALENDAR_IDS = [
    "jason@medtechcto.com",
    "jason.glithero@gmail.com",
    # "TEAMS_CALENDAR_ID@group.calendar.google.com",
    # "MEDHIVE_CALENDAR_ID@group.calendar.google.com",
]
```

### Phase 1 completion check

Run `python -c "import config; print(config.ALARM_LEAD_TIME_MINUTES)"` from
`fedora/alarm_daemon/` with the venv active. Should print `10`.

---

## Phase 2: Google Calendar client

### File: `alarm_daemon/calendar_client.py`

#### Dataclass

```python
from dataclasses import dataclass
from datetime import datetime

@dataclass
class CalendarEvent:
    event_id: str
    calendar_id: str
    title: str
    start_dt: datetime   # always timezone-aware
    end_dt: datetime     # always timezone-aware
    location: str
    description: str
```

#### CalendarClient class

OAuth2 flow using `google-auth-oauthlib.flow.InstalledAppFlow` with scope
`https://www.googleapis.com/auth/calendar.readonly`. Token stored at
`GOOGLE_TOKEN_PATH`. On first run, opens browser for consent. On subsequent
runs, calls `credentials.refresh(Request())` silently if expired.

**`get_upcoming_events(lookahead_minutes=120) -> list[CalendarEvent]`**

For each calendar ID in `config.CALENDAR_IDS`, call
`service.events().list()` with:
- `calendarId=calendar_id`
- `timeMin=now.isoformat()`
- `timeMax=(now + timedelta(minutes=lookahead_minutes)).isoformat()`
- `singleEvents=True` (expands recurring events)
- `orderBy='startTime'`

Normalize each event:
- `event_id`: `item['id']`
- `title`: `item.get('summary', 'Untitled Event')`
- `start_dt`: parse from `item['start'].get('dateTime')`. If `dateTime` is
  absent (all-day event, only `date` key present), skip the event entirely
  and log at DEBUG level.
- `end_dt`: same pattern as `start_dt`.
- All datetimes must be timezone-aware. Use `datetime.fromisoformat()` which
  handles offset-aware strings natively in Python 3.11+. For 3.10, use
  `dateutil.parser.isoparse()` (add `python-dateutil` to requirements.txt).

Return the combined list across all calendars, sorted by `start_dt`.

### Phase 2 completion check

Create a temporary `test_calendar.py` at `fedora/` root:
```python
import sys
sys.path.insert(0, 'alarm_daemon')
from calendar_client import CalendarClient
client = CalendarClient()
events = client.get_upcoming_events(lookahead_minutes=1440)
for e in events[:5]:
    print(f"{e.start_dt.strftime('%Y-%m-%d %H:%M %Z')} | {e.title} | {e.calendar_id}")
```
Run it. Confirm 5 real events print with correct times in America/New_York.
Delete `test_calendar.py` before proceeding to Phase 3.

---

## Phase 3: State database

### File: `alarm_daemon/state_db.py`

SQLite database at path from `config.STATE_DB_PATH`. Create parent directory
if it does not exist (`os.makedirs(..., exist_ok=True)`).

#### Schema

```sql
CREATE TABLE IF NOT EXISTS scheduled_alarms (
    event_id TEXT PRIMARY KEY,
    calendar_id TEXT NOT NULL,
    title TEXT NOT NULL,
    start_dt TEXT NOT NULL,
    alarm_fire_dt TEXT NOT NULL,
    systemd_unit_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alarm_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    action TEXT NOT NULL,
    snooze_minutes INTEGER,
    actioned_at TEXT NOT NULL
);
```

All datetime fields stored as ISO8601 strings with UTC offset.

#### StateDB class methods

- `is_scheduled(event_id: str) -> bool`
- `add_alarm(event: CalendarEvent, alarm_fire_dt: datetime, unit_name: str) -> None`
- `remove_alarm(event_id: str) -> None`
- `get_all_scheduled() -> list[dict]` — returns all rows as dicts
- `log_action(event_id: str, action: str, snooze_minutes: int = None) -> None`
  — action values: `"fired"`, `"dismissed"`, `"snoozed"`

Use context managers (`with sqlite3.connect(...) as conn`) for all operations.

### Phase 3 completion check

Create `test_state_db.py`, insert a dummy alarm, confirm `is_scheduled`
returns True, log a dismissal, confirm the history row exists, remove the
alarm, confirm `is_scheduled` returns False. Delete test file before Phase 4.

---

## Phase 4: Alarm scheduler

### File: `alarm_daemon/alarm_scheduler.py`

#### Unit naming

```python
import hashlib

def make_unit_name(event_id: str) -> str:
    h = hashlib.sha256(event_id.encode()).hexdigest()[:12]
    return f"calendar-alarm-{h}.service"
```

#### AlarmScheduler class

**`schedule_alarm(event: CalendarEvent, lead_time_minutes: int) -> str | None`**

Compute `alarm_fire_dt = event.start_dt - timedelta(minutes=lead_time_minutes)`.

Convert to local time for `systemd-run`:
```python
from datetime import timezone
import time

local_dt = alarm_fire_dt.astimezone()
timestamp_str = local_dt.strftime("%Y-%m-%d %H:%M:%S")
```

Build the popup command:
```
/home/jason/Documents/git/alarm-clock/fedora/venv/bin/python
/home/jason/Documents/git/alarm-clock/fedora/alarm_popup/popup.py
--event-id <event_id>
--title "<title>"
--start-time "<HH:MM AM/PM>"
```

Call `systemd-run`:
```python
import subprocess

unit_name = make_unit_name(event.event_id)
cmd = [
    "systemd-run", "--user",
    f"--on-calendar={timestamp_str}",
    f"--unit={unit_name.replace('.service', '')}",
    "--",
    popup_python_path,
    popup_script_path,
    "--event-id", event.event_id,
    "--title", event.title,
    "--start-time", event.start_dt.strftime("%-I:%M %p"),
]
result = subprocess.run(cmd, capture_output=True, text=True)
if result.returncode != 0:
    log.error(f"systemd-run failed: {result.stderr}")
    return None
return unit_name
```

If `alarm_fire_dt` is in the past (compare to `datetime.now(timezone.utc)`),
log at WARNING level and return `None` without calling `systemd-run`.

**`cancel_alarm(unit_name: str) -> None`**

```python
subprocess.run(["systemctl", "--user", "stop", unit_name],
               capture_output=True)
```

**`list_active_alarm_units() -> list[str]`**

```python
result = subprocess.run(
    ["systemctl", "--user", "list-timers", "--output=json", "--no-pager"],
    capture_output=True, text=True
)
# parse JSON, filter by unit names starting with "calendar-alarm-"
```

### Phase 4 completion check

Schedule a test timer 2 minutes from now with a dummy event. Confirm it
appears in `systemctl --user list-timers`. Cancel it. Confirm it is gone.

---

## Phase 5: GTK4 alarm popup

### File: `alarm_popup/popup.py`

Launched as a standalone subprocess by systemd at alarm time.

#### CLI arguments

```python
import argparse
parser = argparse.ArgumentParser()
parser.add_argument("--event-id", required=True)
parser.add_argument("--title", required=True)
parser.add_argument("--start-time", required=True)
args = parser.parse_args()
```

#### Sound playback

```python
import subprocess
sound_proc = subprocess.Popen(
    ["paplay", "--volume=65536", config.ALARM_SOUND_PATH]
)
```

Kill with `sound_proc.terminate()` on dismiss or snooze.

#### GTK4 window

```python
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
```

Window properties:
- `set_title("Calendar Alarm")`
- `set_default_size(420, 240)`
- `set_resizable(False)`
- After realize: `present()` to bring to front

Layout (vertical `GtkBox`, spacing=16, margin=24):
- `GtkLabel` — event title, bold, font size 18
- `GtkLabel` — "Starting at {start_time}", font size 13, muted color
- `GtkDropDown` — populated from `config.SNOOZE_OPTIONS_MINUTES`,
  display as "5 minutes", "10 minutes", etc.
- Horizontal `GtkBox` with two `GtkButton`s: "Snooze" and "Dismiss"

#### Button handlers

**Dismiss:**
```python
def on_dismiss(button):
    sound_proc.terminate()
    db.log_action(args.event_id, "dismissed")
    app.quit()
```

**Snooze:**
```python
def on_snooze(button):
    selected = snooze_dropdown.get_selected()
    minutes = config.SNOOZE_OPTIONS_MINUTES[selected]
    sound_proc.terminate()
    db.log_action(args.event_id, "snoozed", snooze_minutes=minutes)
    # reschedule popup directly via systemd-run, bypassing the daemon
    fire_dt = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    local_str = fire_dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    subprocess.Popen([
        "systemd-run", "--user",
        f"--on-calendar={local_str}",
        "--",
        sys.executable, __file__,
        "--event-id", args.event_id,
        "--title", args.title,
        "--start-time", args.start_time,
    ])
    app.quit()
```

Note: the snooze reschedule does not go through the daemon and does not create
a new `scheduled_alarms` record. It is a raw one-shot re-fire of the popup
only. The daemon will not re-schedule the original event because it is already
in `alarm_history`.

### Phase 5 completion check

Run `popup.py` directly with dummy args:
```
python fedora/alarm_popup/popup.py \
  --event-id test123 \
  --title "Test Meeting" \
  --start-time "2:30 PM"
```
Confirm window appears, sound plays, snooze and dismiss both work correctly.

---

## Phase 6: Main daemon loop

### File: `alarm_daemon/main.py`

#### Startup sequence

```python
import logging
import signal
import time
from logging.handlers import RotatingFileHandler
from datetime import timezone
import os

# 1. Configure logging
os.makedirs(os.path.dirname(config.LOG_PATH), exist_ok=True)
handler = RotatingFileHandler(config.LOG_PATH, maxBytes=5*1024*1024, backupCount=3)
logging.basicConfig(handlers=[handler], level=config.LOG_LEVEL,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# 2. Initialize modules
db = StateDB()
client = CalendarClient()   # triggers OAuth browser flow if needed
scheduler = AlarmScheduler()

# 3. Signal handling
def handle_shutdown(signum, frame):
    log.info("Shutdown signal received. Exiting cleanly.")
    # do NOT cancel active timers on crash/shutdown — let them fire
    raise SystemExit(0)

signal.signal(signal.SIGTERM, handle_shutdown)
signal.signal(signal.SIGINT, handle_shutdown)
```

#### Startup reconciliation

Before entering the poll loop, reconcile the DB against active systemd units:
```python
active_units = scheduler.list_active_alarm_units()
for record in db.get_all_scheduled():
    if record["systemd_unit_name"] not in active_units:
        event_start = datetime.fromisoformat(record["start_dt"])
        if event_start > datetime.now(timezone.utc):
            log.info(f"Rescheduling stale record: {record['title']}")
            # reconstruct CalendarEvent and reschedule
        else:
            log.info(f"Removing expired stale record: {record['title']}")
            db.remove_alarm(record["event_id"])
```

#### Poll loop

```python
while True:
    try:
        events = client.get_upcoming_events(
            lookahead_minutes=config.ALARM_LEAD_TIME_MINUTES + 30
        )
        for event in events:
            if not db.is_scheduled(event.event_id):
                unit_name = scheduler.schedule_alarm(
                    event, config.ALARM_LEAD_TIME_MINUTES
                )
                if unit_name:
                    db.add_alarm(event, unit_name)
                    log.info(f"Scheduled alarm: {event.title} at {event.start_dt}")
        # clean up past alarms from DB
        for record in db.get_all_scheduled():
            start = datetime.fromisoformat(record["start_dt"])
            if start < datetime.now(timezone.utc):
                db.remove_alarm(record["event_id"])
    except Exception as e:
        log.error(f"Poll cycle error: {e}", exc_info=True)

    time.sleep(config.CALENDAR_POLL_INTERVAL_SECONDS)
```

### Phase 6 completion check

Run `main.py` directly in a terminal. Confirm it authenticates, logs upcoming
events, schedules at least one alarm if events exist within the lookahead
window, and sleeps cleanly. Let it run for one full poll cycle minimum.

---

## Phase 7: Systemd service file

### File: `systemd/calendar-alarm.service`

```ini
[Unit]
Description=Google Calendar Alarm Daemon
After=network-online.target graphical-session.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/home/jason/Documents/git/alarm-clock/fedora/venv/bin/python \
    /home/jason/Documents/git/alarm-clock/fedora/alarm_daemon/main.py
WorkingDirectory=/home/jason/Documents/git/alarm-clock/fedora
Restart=on-failure
RestartSec=30
Environment=DISPLAY=:0
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus

[Install]
WantedBy=default.target
```

The `DISPLAY` and `DBUS_SESSION_BUS_ADDRESS` lines are mandatory. Without
them, `paplay` and the GTK4 popup will fail silently when launched by systemd
outside of the graphical session context.

---

## Phase 8: Install script

### File: `scripts/install.sh`

```bash
#!/usr/bin/env bash
set -e

REPO_ROOT="/home/jason/Documents/git/alarm-clock"
FEDORA_ROOT="$REPO_ROOT/fedora"
SERVICE_NAME="calendar-alarm"

echo "Creating Python virtual environment..."
python3 -m venv "$FEDORA_ROOT/venv"
"$FEDORA_ROOT/venv/bin/pip" install --upgrade pip
"$FEDORA_ROOT/venv/bin/pip" install -r "$FEDORA_ROOT/requirements.txt"

echo "Creating state directory..."
mkdir -p "$HOME/.local/share/calendar-alarm"

echo "Installing systemd user service..."
mkdir -p "$HOME/.config/systemd/user"
cp "$FEDORA_ROOT/systemd/$SERVICE_NAME.service" \
   "$HOME/.config/systemd/user/$SERVICE_NAME.service"

systemctl --user daemon-reload
systemctl --user enable "$SERVICE_NAME"

echo ""
echo "Install complete."
echo ""
echo "Before starting the service, copy your Google OAuth credentials:"
echo "  cp /path/to/credentials.json $FEDORA_ROOT/credentials/credentials.json"
echo ""
echo "Then copy .env.example to .env and edit as needed:"
echo "  cp $FEDORA_ROOT/.env.example $FEDORA_ROOT/.env"
echo ""
echo "Start the service:"
echo "  systemctl --user start $SERVICE_NAME"
echo ""
echo "Check status:"
echo "  systemctl --user status $SERVICE_NAME"
echo "  journalctl --user -u $SERVICE_NAME -f"
```

Make executable: `chmod +x scripts/install.sh`

---

## Alarm sound

`sounds/alarm.ogg` must be a real audio file. If you do not have one, Claude
Code should download a suitable free alarm sound from freesound.org or
generate a simple tone using:

```bash
# requires sox
sox -n -r 44100 -c 1 sounds/alarm.ogg \
    synth 1 sine 880 fade 0 1 0.1 repeat 4
```

Or point `ALARM_SOUND_PATH` in `.env` to any existing `.ogg` or `.wav` file
on the system (e.g. `/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga`
which exists on most Fedora installs).

---

## Phase 9: Alarm Manager GUI

### New files

```text
fedora/
├── alarm_manager/
│   ├── __init__.py
│   └── manager.py
└── calendar-alarm-manager.desktop
```

### Changes to existing files

| File | Change |
|---|---|
| `alarm_daemon/config.py` | Anchor `load_dotenv()` and all relative paths to `Path(__file__).parent.parent` so the app works regardless of CWD |
| `alarm_daemon/state_db.py` | Add `unsuppress(event_id)` and `is_suppressed(event_id)` methods |
| `alarm_daemon/main.py` | Poll loop checks `db.is_suppressed()` before scheduling, so manager-cancelled events are not rescheduled |
| `scripts/install.sh` | Install `.desktop` file to `~/.local/share/applications/` and run `update-desktop-database` |

### state_db.py additions

```python
def is_suppressed(self, event_id: str) -> bool:
    """Returns True if this event was explicitly cancelled from the manager."""

def unsuppress(self, event_id: str) -> None:
    """Remove the 'cancelled' history record so the daemon will reschedule."""
```

### manager.py design

Launched as a standalone GTK4 app (no Libadwaita). Queries Google Calendar directly via
`CalendarClient` — does not rely on what the daemon has pre-scheduled.

#### Header bar

- **Left:** `GtkDropDown` time range selector — Today / Tomorrow / Work Week / Next 7 Days
  - "Work Week" = Monday–Friday of the current calendar week
  - Changing the range immediately refreshes the event list
- **Right:** "Refresh" button (re-queries calendar and DB), "Light Mode"/"Dark Mode" toggle
  - Theme toggle sets `gtk-application-prefer-dark-theme` on `Gtk.Settings.get_default()`

#### Tabs

**Events tab** — `GtkNotebook` page, `GtkScrolledWindow` > `GtkListBox`

Each row shows one calendar event. Four possible statuses determined at render time:

| Status | Condition | Badge color |
|---|---|---|
| `scheduled` | `event_id` in `scheduled_alarms` | Green `#33d17a` |
| `suppressed` | `is_suppressed(event_id)` returns True | Amber `#e5a50a` |
| `past` | `alarm_fire_dt <= now` and not scheduled | Greyed out |
| `pending` | None of the above | No badge |

Row layout (horizontal `GtkBox`):

- **Info column** (expands): bold title, date/time, calendar ID
- **Status badge**: label with injected CSS class (`alarm-scheduled`, `alarm-cancelled`, `alarm-past`)
- **Action column** (scheduled and pending only): "Lead time (min)" label + `GtkSpinButton` (1–120) + action button
- **Separator**
- **Destructive button**

Action button and destructive button behaviour by status:

| Status | Action button | Destructive button |
|---|---|---|
| `scheduled` | "Update Alarm" — cancels existing timer, reschedules with new lead time | "Cancel Alarm" — cancels timer, removes from DB, logs `"cancelled"` to history |
| `pending` | "Schedule" — schedules a new timer with chosen lead time | "Skip" — logs `"cancelled"` to history without any timer to cancel |
| `suppressed` | (none) | "Re-enable" — calls `db.unsuppress()`, daemon will reschedule on next poll |
| `past` | (none) | (none) |

**History tab** — last 100 `alarm_history` rows, newest first. Columns: event title
(looked up from `scheduled_alarms`; falls back to `event_id`), action label, timestamp.

#### CSS

Injected via `Gtk.CssProvider` at activate time (bypasses theme gaps in COSMIC):

```css
.alarm-scheduled { color: #33d17a; font-weight: bold; }
.alarm-cancelled  { color: #e5a50a; font-weight: bold; }
.alarm-past       { opacity: 0.45; }
```

#### ListBox refresh

The `GtkListBox` is created once and repopulated in-place on every refresh call using
`get_row_at_index(0)` in a loop (not `get_first_child()`, which hits internal GTK widgets).
The `GtkNotebook` is never torn down.

### Desktop file

Installed to `~/.local/share/applications/calendar-alarm-manager.desktop`.

**Critical fields:**

```ini
Exec=/home/jason/Documents/git/alarm-clock/fedora/venv/bin/python \
     /home/jason/Documents/git/alarm-clock/fedora/alarm_manager/manager.py
Path=/home/jason/Documents/git/alarm-clock/fedora
```

`Path=` is mandatory. Without it, app-launcher launches use an unknown CWD and `load_dotenv()`
cannot find `.env`. This is the primary reason a GTK4 app works from the terminal but not
from the COSMIC app launcher.

### Phase 9 completion check

```bash
# Install desktop file
cp fedora/calendar-alarm-manager.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications

# Confirm CLI launch works
cd ~/Documents/git/alarm-clock/fedora
venv/bin/python alarm_manager/manager.py
```

Verify:

- All today's calendar events appear (not just daemon-pre-scheduled ones)
- Time range dropdown changes the list
- Schedule / Cancel Alarm / Skip buttons reflect in DB immediately after Refresh
- Cancelled events show amber "Cancelled" badge and "Re-enable" button
- Scheduled events show green "Alarm at HH:MM" badge and "Update Alarm" button
- App launches from COSMIC app launcher without error

---

## Full phase sequence summary

| Phase | File(s) | Test before proceeding |
|---|---|---|
| 1 | Scaffold, config.py, requirements.txt | Import config, print a value |
| 2 | calendar_client.py | Print next 5 events from real calendar |
| 3 | state_db.py | Insert, query, remove dummy record |
| 4 | alarm_scheduler.py | Schedule and cancel a real test timer |
| 5 | alarm_popup/popup.py | Run popup standalone with dummy args |
| 6 | main.py | Full poll cycle, confirm alarm scheduled |
| 7 | calendar-alarm.service | Install and confirm service loads |
| 8 | install.sh | Clean install on fresh terminal |
| 9 | alarm_manager/manager.py, calendar-alarm-manager.desktop | Launch from CLI and COSMIC app launcher; all event statuses correct |
