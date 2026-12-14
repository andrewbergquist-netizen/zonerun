#!/bin/bash
# Adds a ZoneRun icon to the desktop and app menu so the full-screen app can be reopened
# after Exit without rebooting.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
chmod +x "$DIR/deploy/kiosk.sh"
ENTRY="[Desktop Entry]
Type=Application
Name=ZoneRun
Comment=Open the ZoneRun treadmill screen
Exec=$DIR/deploy/kiosk.sh
Icon=applications-sports
Terminal=false
Categories=Utility;"
mkdir -p "$HOME/.local/share/applications"
echo "$ENTRY" > "$HOME/.local/share/applications/zonerun.desktop"
if [ -d "$HOME/Desktop" ]; then
  echo "$ENTRY" > "$HOME/Desktop/zonerun.desktop"
  chmod +x "$HOME/Desktop/zonerun.desktop"
fi
echo "  ZoneRun icon added to the desktop and app menu"
