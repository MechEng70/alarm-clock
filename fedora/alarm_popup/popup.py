import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'alarm_daemon'))
import config
from state_db import StateDB

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib

db = StateDB()
sound_proc = None


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--start-time", required=True)
    return parser.parse_args()


def play_sound():
    global sound_proc
    sound_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), '..', config.ALARM_SOUND_PATH)
        if not os.path.isabs(config.ALARM_SOUND_PATH)
        else config.ALARM_SOUND_PATH
    )
    if os.path.exists(sound_path):
        sound_proc = subprocess.Popen(["paplay", "--volume=65536", sound_path])
    else:
        sys.stderr.write(f"Alarm sound not found: {sound_path}\n")


def stop_sound():
    global sound_proc
    if sound_proc and sound_proc.poll() is None:
        sound_proc.terminate()


def on_activate(app, args):
    win = Gtk.ApplicationWindow(application=app)
    win.set_title("Calendar Alarm")
    win.set_default_size(420, 240)
    win.set_resizable(False)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    outer.set_margin_top(24)
    outer.set_margin_bottom(24)
    outer.set_margin_start(24)
    outer.set_margin_end(24)

    title_label = Gtk.Label(label=args.title)
    title_label.set_wrap(True)
    title_label.set_xalign(0)
    title_label.add_css_class("heading")
    attrs = title_label.get_attributes() or __import__("gi.repository.Pango", fromlist=["AttrList"]).AttrList()
    title_label.set_markup(f"<span size='18000' weight='bold'>{GLib.markup_escape_text(args.title)}</span>")
    outer.append(title_label)

    time_label = Gtk.Label(label=f"Starting at {args.start_time}")
    time_label.set_xalign(0)
    time_label.set_markup(
        f"<span size='13000' alpha='70%'>Starting at {GLib.markup_escape_text(args.start_time)}</span>"
    )
    outer.append(time_label)

    snooze_strings = Gtk.StringList()
    for m in config.SNOOZE_OPTIONS_MINUTES:
        snooze_strings.append(f"{m} minutes")
    snooze_dropdown = Gtk.DropDown(model=snooze_strings)
    snooze_dropdown.set_selected(0)
    outer.append(snooze_dropdown)

    btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    btn_box.set_homogeneous(True)

    snooze_btn = Gtk.Button(label="Snooze")
    dismiss_btn = Gtk.Button(label="Dismiss")
    dismiss_btn.add_css_class("suggested-action")

    btn_box.append(snooze_btn)
    btn_box.append(dismiss_btn)
    outer.append(btn_box)

    win.set_child(outer)

    def on_dismiss(button):
        stop_sound()
        db.log_action(args.event_id, "dismissed", title=args.title)
        app.quit()

    def on_snooze(button):
        selected = snooze_dropdown.get_selected()
        minutes = config.SNOOZE_OPTIONS_MINUTES[selected]
        stop_sound()
        db.log_action(args.event_id, "snoozed", snooze_minutes=minutes, title=args.title)
        fire_dt = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        local_str = fire_dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        subprocess.Popen([
            "/usr/bin/systemd-run", "--user",
            f"--on-calendar={local_str}",
            "--",
            sys.executable, os.path.abspath(__file__),
            "--event-id", args.event_id,
            "--title", args.title,
            "--start-time", args.start_time,
        ])
        app.quit()

    dismiss_btn.connect("clicked", on_dismiss)
    snooze_btn.connect("clicked", on_snooze)

    win.present()


def main():
    args = parse_args()
    play_sound()
    app = Gtk.Application(application_id="com.example.CalendarAlarm")
    app.connect("activate", on_activate, args)
    app.run([])


if __name__ == "__main__":
    main()
