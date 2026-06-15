#!/usr/bin/env bash
set -e

REPO_ROOT="/home/jason/Documents/git/alarm-clock"
FEDORA_ROOT="$REPO_ROOT/fedora"
SERVICE_NAME="calendar-alarm"

echo "=== Calendar Alarm Daemon Installer ==="
echo ""

# Check system dependencies
echo "Checking system dependencies..."
if ! python3 -c "import gi" &>/dev/null; then
    echo "ERROR: python3-gobject is not installed."
    echo "Run: sudo dnf install python3-gobject python3-gobject-devel cairo-gobject-devel gobject-introspection-devel python3-devel"
    exit 1
fi
echo "  python3-gobject: OK"

if ! command -v paplay &>/dev/null; then
    echo "WARNING: paplay not found. Alarm sound will not play."
    echo "  Install with: sudo dnf install pipewire-utils"
fi

if ! command -v sox &>/dev/null; then
    echo "WARNING: sox not found. Alarm sound file not generated."
    echo "  Install with: sudo dnf install sox"
    echo "  Or set ALARM_SOUND_PATH in .env to an existing .ogg/.wav file."
fi

echo ""
echo "Creating Python virtual environment..."
python3 -m venv --system-site-packages "$FEDORA_ROOT/venv"
"$FEDORA_ROOT/venv/bin/pip" install --quiet --upgrade pip
"$FEDORA_ROOT/venv/bin/pip" install --quiet -r "$FEDORA_ROOT/requirements.txt"
echo "  venv: OK"

echo ""
echo "Creating state directory..."
mkdir -p "$HOME/.local/share/calendar-alarm"
echo "  $HOME/.local/share/calendar-alarm: OK"

echo ""
echo "Generating alarm sound..."
if command -v sox &>/dev/null; then
    sox -n -r 44100 -c 1 "$FEDORA_ROOT/sounds/alarm.ogg" \
        synth 0.8 sine 880 fade h 0 0.8 0.6 gain -6 \
        pad 0.3 repeat 5
    echo "  sounds/alarm.ogg: generated"
else
    echo "  Skipped (sox not installed)"
fi

echo ""
echo "Installing systemd user service..."
mkdir -p "$HOME/.config/systemd/user"
cp "$FEDORA_ROOT/systemd/$SERVICE_NAME.service" \
   "$HOME/.config/systemd/user/$SERVICE_NAME.service"
systemctl --user daemon-reload
systemctl --user enable "$SERVICE_NAME"
echo "  $SERVICE_NAME.service: installed and enabled"

echo ""
echo "Installing alarm manager desktop entry..."
mkdir -p "$HOME/.local/share/applications"
cp "$FEDORA_ROOT/calendar-alarm-manager.desktop" \
   "$HOME/.local/share/applications/calendar-alarm-manager.desktop"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
echo "  calendar-alarm-manager.desktop: installed"

echo ""
echo "=== Install complete ==="
echo ""
echo "Next steps:"
echo ""
echo "1. Place your Google OAuth credentials:"
echo "   cp /path/to/credentials.json $FEDORA_ROOT/credentials/credentials.json"
echo ""
echo "2. Copy and edit the environment file:"
echo "   cp $FEDORA_ROOT/.env.example $FEDORA_ROOT/.env"
echo ""
echo "3. Start the service (first run opens a browser for Google OAuth consent):"
echo "   systemctl --user start $SERVICE_NAME"
echo ""
echo "4. Check status and logs:"
echo "   systemctl --user status $SERVICE_NAME"
echo "   journalctl --user -u $SERVICE_NAME -f"
