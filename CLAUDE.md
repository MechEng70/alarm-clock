# Calendar Alarm Clock — Project Context

## What this is

Two independent apps (no shared code) that poll Google Calendar and Microsoft Outlook, compute alarm fire times based on a configurable lead time, deduplicate against already-scheduled alarms, and deliver a full alarm experience with sound and a dismiss/snooze UI.

- **Fedora app:** Python daemon running as a systemd user service. GTK4 popup for alarm delivery. Sound via `paplay`. Scheduling via `systemd-run` transient timers.
- **Android app:** Native Kotlin app. Google Calendar + Microsoft Outlook (Graph API). Delivery via Android `alarm-clock` intents. Room database for local state. (Not yet built.)

The two apps are architecturally mirrored in logic but entirely independent in code and toolchain.

---

## Repository layout

```
alarm-clock/
├── fedora/                  # Python daemon + GTK4 popup
│   ├── alarm_daemon/
│   ├── alarm_popup/
│   ├── sounds/
│   ├── systemd/
│   ├── scripts/
│   ├── credentials/         # gitignored — never commit
│   ├── .env.example
│   └── requirements.txt
├── android/                 # Kotlin app (future)
└── CLAUDE.md
```

---

## Fedora app: key facts

**Python version:** 3.10+ required.

**Venv location:** `fedora/venv/` — always activate before running anything.

**All paths are absolute** in the systemd service file. Base path is `/home/jason/Documents/git/alarm-clock/fedora/`.

**Config** is loaded from `fedora/.env` via `python-dotenv`. Never hardcode values. The `.env.example` file documents all available keys.

**Credentials** live in `fedora/credentials/`. This directory is gitignored. `credentials.json` is the Google OAuth client secret downloaded from Google Cloud Console. `token.json` is written automatically on first OAuth consent and refreshed silently thereafter.

**Google Calendar OAuth scope:** `https://www.googleapis.com/auth/calendar.readonly` only. Read-only, no write access needed.

**Calendars to poll** (all under `jason@medtechcto.com`):
- `jason@medtechcto.com` (MedTechCTO, primary)
- `jason.glithero@gmail.com` (Personal)
- Teams calendar (GAS-created — confirm ID from Google Calendar settings)
- MedHive calendar (GAS-created — confirm ID from Google Calendar settings)
- Holidays in United States (read-only — can be excluded from alarms)

**Poll interval:** 300 seconds (5 minutes) default, configurable via `CALENDAR_POLL_INTERVAL_SECONDS`.

**Default lead time:** 10 minutes before event start, configurable via `ALARM_LEAD_TIME_MINUTES`.

**Snooze options:** 5, 10, 15, 20 minutes, configurable via `SNOOZE_OPTIONS_MINUTES` as a comma-separated list.

**State database:** SQLite at `~/.local/share/calendar-alarm/state.db`. Two tables: `scheduled_alarms` and `alarm_history`. Never delete this file while the daemon is running.

**Systemd unit naming:** `calendar-alarm-<12-char sha256 of event_id>.service`. Stable and collision-resistant.

**Log file:** `~/.local/share/calendar-alarm/daemon.log`. Rotating, 5MB max, 3 backups kept.

---

## Critical environment variables for systemd

The systemd service file must explicitly set these two environment variables or GTK4 and `paplay` will fail silently when launched outside a user session:

```ini
Environment=DISPLAY=:0
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
```

This is the single most common failure point for GTK apps launched from systemd user services under Wayland/COSMIC. Do not omit these.

---

## Known edge cases — handle from the start

- **All-day events** have a `date` type start/end, not `dateTime`. Filter these out or handle separately — do not attempt to schedule alarms for all-day events without explicit user config to do so.
- **Missing event title:** `summary` field may be absent. Always fall back to `"Untitled Event"`.
- **Timezone:** `systemd-run` timestamps must be in local time (America/New_York), not UTC. Python datetime handling must account for this explicitly.
- **Stale DB records:** On daemon startup, reconcile `scheduled_alarms` table against active systemd units via `systemctl --user list-timers`. Remove DB records whose units no longer exist and reschedule if the event is still in the future.
- **Alarm fire time in the past:** If `event.start_dt - lead_time` is already past when the daemon polls, skip and log. Do not attempt to schedule a retroactive alarm.
- **Snooze is local-only:** Snooze state is never written back to Google Calendar. It lives entirely in `alarm_history` in the local SQLite DB.

---

## Module responsibilities (Fedora)

| File | Responsibility |
|---|---|
| `alarm_daemon/config.py` | Load `.env`, expose typed constants |
| `alarm_daemon/calendar_client.py` | OAuth2, Calendar API polling, event normalization |
| `alarm_daemon/state_db.py` | SQLite read/write, duplicate detection, history logging |
| `alarm_daemon/alarm_scheduler.py` | `systemd-run` scheduling, unit listing, cancellation |
| `alarm_daemon/main.py` | Daemon loop, startup reconciliation, signal handling |
| `alarm_popup/popup.py` | GTK4 alarm window, sound, dismiss, snooze re-scheduling |

---

## Phase build order

Build and test each phase before starting the next. Do not skip ahead.

1. Scaffold + dependencies
2. `calendar_client.py` — test standalone, print next 5 events before proceeding
3. `state_db.py` — test standalone with dummy data
4. `alarm_scheduler.py` — test standalone, schedule and cancel a test timer
5. `alarm_popup/popup.py` — test standalone with dummy args
6. `main.py` — integrate all modules, test full cycle
7. Systemd service file + install script

---

## What not to do

- Do not use Libadwaita. GTK4 only for the popup, keeping the dependency surface small.
- Do not write back to Google Calendar for any reason.
- Do not store credentials in `.env` or anywhere other than `credentials/`.
- Do not use `root` or `sudo` for anything. This is a fully user-space application: systemd user service, user-level timers, user-level DBus.
- Do not auto-refresh OAuth tokens by deleting `token.json`. Let `google-auth-oauthlib` handle refresh automatically.
