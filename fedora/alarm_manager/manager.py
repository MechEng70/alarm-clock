import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'alarm_daemon'))
import config
from alarm_scheduler import AlarmScheduler
from calendar_client import CalendarClient, CalendarEvent
from state_db import StateDB

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib, Gdk

db = StateDB()
scheduler = AlarmScheduler()
calendar_client = CalendarClient()

RANGES = [
    ("Today",       lambda: _minutes_until_end_of_day(0)),
    ("Tomorrow",    lambda: _minutes_until_end_of_day(1)),
    ("Work Week",   lambda: _minutes_until_end_of_work_week()),
    ("Next 7 Days", lambda: 7 * 24 * 60),
]

APP_CSS = b"""
.alarm-scheduled { color: #33d17a; font-weight: bold; }
.alarm-cancelled  { color: #e5a50a; font-weight: bold; }
.alarm-past       { opacity: 0.45; }
"""


def _apply_css() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(APP_CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


def _minutes_until_end_of_day(offset_days: int) -> int:
    now = datetime.now().astimezone()
    target = (now + timedelta(days=offset_days)).replace(
        hour=23, minute=59, second=59, microsecond=0
    )
    return max(60, int((target - now).total_seconds() / 60))


def _minutes_until_end_of_work_week() -> int:
    now = datetime.now().astimezone()
    weekday = now.weekday()
    days_until_friday = (4 - weekday) if weekday <= 4 else (4 + 7 - weekday)
    target = (now + timedelta(days=days_until_friday)).replace(
        hour=23, minute=59, second=59, microsecond=0
    )
    return max(60, int((target - now).total_seconds() / 60))


# ── Event status ──────────────────────────────────────────────────────────────

def _event_status(event: CalendarEvent) -> str:
    alarm_fire_dt = event.start_dt - timedelta(minutes=config.ALARM_LEAD_TIME_MINUTES)
    if db.is_scheduled(event.event_id):
        return "scheduled"
    if db.is_suppressed(event.event_id):
        return "suppressed"
    if alarm_fire_dt <= datetime.now(timezone.utc):
        return "past"
    return "pending"


# ── ListBox helpers ───────────────────────────────────────────────────────────

def _clear(listbox: Gtk.ListBox) -> None:
    row = listbox.get_row_at_index(0)
    while row is not None:
        listbox.remove(row)
        row = listbox.get_row_at_index(0)


def _placeholder(text: str) -> Gtk.ListBoxRow:
    row = Gtk.ListBoxRow()
    row.set_selectable(False)
    lbl = Gtk.Label(label=text)
    lbl.set_margin_top(48)
    lbl.set_margin_bottom(48)
    lbl.set_opacity(0.5)
    row.set_child(lbl)
    return row


# ── Events tab ────────────────────────────────────────────────────────────────

def build_event_row(event: CalendarEvent, status: str, refresh_cb) -> Gtk.ListBoxRow:
    row = Gtk.ListBoxRow()
    row.set_selectable(False)

    outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    outer.set_margin_top(12)
    outer.set_margin_bottom(12)
    outer.set_margin_start(16)
    outer.set_margin_end(16)

    if status == "past":
        outer.add_css_class("alarm-past")

    # Info column
    info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    info.set_hexpand(True)
    info.set_valign(Gtk.Align.CENTER)

    title_lbl = Gtk.Label()
    title_lbl.set_markup(f"<b>{GLib.markup_escape_text(event.title)}</b>")
    title_lbl.set_xalign(0)
    title_lbl.set_ellipsize(3)
    info.append(title_lbl)

    local_start = event.start_dt.astimezone()
    time_lbl = Gtk.Label(label=local_start.strftime("%a %-d %b · %-I:%M %p"))
    time_lbl.set_xalign(0)
    time_lbl.set_opacity(0.6)
    info.append(time_lbl)

    cal_lbl = Gtk.Label(label=event.calendar_id)
    cal_lbl.set_xalign(0)
    cal_lbl.set_opacity(0.5)
    cal_lbl.set_ellipsize(3)
    cal_lbl.set_max_width_chars(50)
    info.append(cal_lbl)

    outer.append(info)

    # Status badge
    record = None
    if status == "scheduled":
        record = next(
            (r for r in db.get_all_scheduled() if r["event_id"] == event.event_id),
            None,
        )
        alarm_dt = (
            datetime.fromisoformat(record["alarm_fire_dt"]).astimezone()
            if record else None
        )
        badge = Gtk.Label(
            label=f"Alarm at {alarm_dt.strftime('%-I:%M %p')}" if alarm_dt else "Scheduled"
        )
        badge.add_css_class("alarm-scheduled")
        badge.set_valign(Gtk.Align.CENTER)
        outer.append(badge)
    elif status == "past":
        badge = Gtk.Label(label="Past")
        badge.set_valign(Gtk.Align.CENTER)
        outer.append(badge)

    # Actions for scheduled and pending
    if status in ("scheduled", "pending"):
        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep.set_margin_top(4)
        sep.set_margin_bottom(4)
        outer.append(sep)

        action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        action_box.set_valign(Gtk.Align.CENTER)

        if status == "scheduled" and record:
            current_lead = max(1, round(
                (event.start_dt - datetime.fromisoformat(record["alarm_fire_dt"])).total_seconds() / 60
            ))
        else:
            current_lead = config.ALARM_LEAD_TIME_MINUTES

        lead_lbl = Gtk.Label(label="Lead time (min)")
        lead_lbl.set_opacity(0.7)
        action_box.append(lead_lbl)

        adj = Gtk.Adjustment(
            value=current_lead, lower=1, upper=120,
            step_increment=1, page_increment=5, page_size=0,
        )
        spin = Gtk.SpinButton(adjustment=adj, climb_rate=1, digits=0)
        action_box.append(spin)

        if status == "scheduled":
            action_btn = Gtk.Button(label="Update Alarm")
            action_btn.set_tooltip_text("Reschedule this alarm with the new lead time")
        else:
            action_btn = Gtk.Button(label="Schedule")
            action_btn.add_css_class("suggested-action")
            action_btn.set_tooltip_text("Schedule an alarm this many minutes before the event")

        action_box.append(action_btn)
        outer.append(action_box)

        sep2 = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep2.set_margin_top(4)
        sep2.set_margin_bottom(4)
        outer.append(sep2)

        cancel_btn = Gtk.Button(label="Cancel Alarm" if status == "scheduled" else "Skip")
        cancel_btn.add_css_class("destructive-action")
        cancel_btn.set_valign(Gtk.Align.CENTER)
        cancel_btn.set_tooltip_text("Cancel and suppress — moves to History where you can re-enable it")
        outer.append(cancel_btn)

        def on_action(_btn, ev=event, s=status, rec=record):
            new_lead = int(spin.get_value())
            if s == "scheduled" and rec:
                scheduler.cancel_alarm(rec["systemd_unit_name"])
                db.remove_alarm(ev.event_id)
            unit_name = scheduler.schedule_alarm(ev, new_lead)
            if unit_name:
                new_fire_dt = ev.start_dt - timedelta(minutes=new_lead)
                db.add_alarm(ev, new_fire_dt, unit_name)
            refresh_cb()

        def on_cancel(_btn, ev=event, s=status, rec=record):
            if s == "scheduled" and rec:
                scheduler.cancel_alarm(rec["systemd_unit_name"])
                db.remove_alarm(ev.event_id)
            db.log_action(ev.event_id, "cancelled", start_dt=ev.start_dt, title=ev.title)
            refresh_cb()

        action_btn.connect("clicked", on_action)
        cancel_btn.connect("clicked", on_cancel)

    row.set_child(outer)
    return row


def populate_events(listbox: Gtk.ListBox, lookahead_minutes: int, refresh_cb) -> None:
    _clear(listbox)
    try:
        events = calendar_client.get_upcoming_events(lookahead_minutes=lookahead_minutes)
    except Exception as e:
        listbox.append(_placeholder(f"Error fetching calendar: {e}"))
        return

    visible = [e for e in events if _event_status(e) != "suppressed"]

    if not visible:
        listbox.append(_placeholder("No events in this range."))
        return

    for event in visible:
        listbox.append(build_event_row(event, _event_status(event), refresh_cb))


# ── History tab ───────────────────────────────────────────────────────────────

def populate_history(listbox: Gtk.ListBox, refresh_cb) -> None:
    _clear(listbox)

    now = datetime.now(timezone.utc)

    # Build title map: today's calendar events (including past) + scheduled_alarms
    today_midnight = datetime.now().astimezone().replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    try:
        todays_events = calendar_client.get_upcoming_events(
            lookahead_minutes=24 * 60,
            time_min=today_midnight,
        )
        title_map = {e.event_id: e.title for e in todays_events}
    except Exception:
        title_map = {}
    title_map.update({r["event_id"]: r["title"] for r in db.get_all_scheduled()})

    with sqlite3.connect(config.STATE_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM alarm_history ORDER BY actioned_at DESC LIMIT 100"
        ).fetchall()
        history = [dict(r) for r in rows]

    if not history:
        listbox.append(_placeholder("No alarm history yet."))
        return

    for entry in history:
        hist_row = Gtk.ListBoxRow()
        hist_row.set_selectable(False)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(16)
        box.set_margin_end(16)

        label_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        label_box.set_hexpand(True)

        stored_title = entry.get("title")
        # Discard stored value if it looks like a raw event_id (no spaces, >30 chars)
        if stored_title and " " not in stored_title and len(stored_title) > 30:
            stored_title = None
        title = stored_title or title_map.get(entry["event_id"]) or "Unknown Event"

        title_lbl = Gtk.Label()
        title_lbl.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        title_lbl.set_xalign(0)
        title_lbl.set_ellipsize(3)
        title_lbl.set_max_width_chars(60)
        label_box.append(title_lbl)

        actioned = datetime.fromisoformat(entry["actioned_at"]).astimezone()
        detail = entry["action"]
        if entry["action"] == "snoozed" and entry["snooze_minutes"]:
            detail = f"snoozed {entry['snooze_minutes']} min"
        detail_lbl = Gtk.Label(
            label=f"{detail}  ·  {actioned.strftime('%b %-d, %-I:%M %p')}"
        )
        detail_lbl.set_xalign(0)
        detail_lbl.set_opacity(0.6)
        detail_lbl.set_ellipsize(3)
        detail_lbl.set_max_width_chars(60)
        label_box.append(detail_lbl)

        box.append(label_box)

        # Re-enable button for cancelled events whose start_dt is still in the future
        if entry["action"] == "cancelled" and entry.get("start_dt"):
            event_start = datetime.fromisoformat(entry["start_dt"])
            if event_start > now:
                reenable_btn = Gtk.Button(label="Re-enable")
                reenable_btn.set_valign(Gtk.Align.CENTER)
                reenable_btn.set_tooltip_text(
                    "Remove cancellation — daemon will reschedule on its next poll"
                )

                def on_reenable(_btn, eid=entry["event_id"]):
                    db.unsuppress(eid)
                    refresh_cb()

                reenable_btn.connect("clicked", on_reenable)
                box.append(reenable_btn)

        hist_row.set_child(box)
        listbox.append(hist_row)


# ── Application ───────────────────────────────────────────────────────────────

def on_activate(app):
    _apply_css()

    gtk_settings = Gtk.Settings.get_default()
    is_dark = [gtk_settings.get_property("gtk-application-prefer-dark-theme")]

    win = Gtk.ApplicationWindow(application=app)
    win.set_title("Calendar Alarm Manager")
    win.set_default_size(740, 560)

    header = Gtk.HeaderBar()

    range_strings = Gtk.StringList()
    for label, _ in RANGES:
        range_strings.append(label)
    range_drop = Gtk.DropDown(model=range_strings)
    range_drop.set_selected(0)
    range_drop.set_tooltip_text("Time range for events")
    header.pack_start(range_drop)

    theme_btn = Gtk.Button(label="Light Mode" if is_dark[0] else "Dark Mode")
    theme_btn.set_tooltip_text("Toggle between dark and light mode")

    def on_toggle_theme(_btn):
        is_dark[0] = not is_dark[0]
        gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark[0])
        theme_btn.set_label("Light Mode" if is_dark[0] else "Dark Mode")

    theme_btn.connect("clicked", on_toggle_theme)
    header.pack_end(theme_btn)

    refresh_btn = Gtk.Button(label="Refresh")
    refresh_btn.set_tooltip_text("Reload calendar and database")
    header.pack_end(refresh_btn)

    win.set_titlebar(header)

    notebook = Gtk.Notebook()
    notebook.set_margin_top(8)
    notebook.set_margin_bottom(8)
    notebook.set_margin_start(8)
    notebook.set_margin_end(8)
    win.set_child(notebook)

    events_listbox = Gtk.ListBox()
    events_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
    events_listbox.add_css_class("boxed-list")
    events_scroll = Gtk.ScrolledWindow()
    events_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    events_scroll.set_vexpand(True)
    events_scroll.set_propagate_natural_height(False)
    events_scroll.set_propagate_natural_width(False)
    events_scroll.set_child(events_listbox)

    history_listbox = Gtk.ListBox()
    history_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
    history_listbox.add_css_class("boxed-list")
    history_scroll = Gtk.ScrolledWindow()
    history_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    history_scroll.set_vexpand(True)
    history_scroll.set_propagate_natural_height(False)
    history_scroll.set_propagate_natural_width(False)
    history_scroll.set_child(history_listbox)

    notebook.append_page(events_scroll, Gtk.Label(label="Events"))
    notebook.append_page(history_scroll, Gtk.Label(label="History"))

    def refresh():
        try:
            idx = range_drop.get_selected()
            lookahead = RANGES[idx][1]()
            populate_events(events_listbox, lookahead, refresh)
            populate_history(history_listbox, refresh)
        except Exception:
            import traceback
            traceback.print_exc()

    refresh()
    refresh_btn.connect("clicked", lambda _: refresh())
    range_drop.connect("notify::selected", lambda *_: refresh())

    win.present()


def main():
    GLib.set_prgname("calendar-alarm-manager")
    GLib.set_application_name("Calendar Alarm Manager")
    app = Gtk.Application(application_id="com.example.CalendarAlarmManager")
    app.connect("activate", on_activate)
    app.run([])


if __name__ == "__main__":
    main()
