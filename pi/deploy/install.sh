#!/bin/bash
# ZoneRun installer for Raspberry Pi OS (Pi 5, desktop image).
# Run from the pi/ folder:  ./deploy/install.sh
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(whoami)"

echo "Installing system packages…"
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip bluez curl
sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser

echo "Creating Python environment…"
python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install --upgrade pip
"$DIR/.venv/bin/pip" install -r "$DIR/requirements.txt"

echo "Allowing Bluetooth access for $USER_NAME…"
sudo usermod -aG bluetooth,dialout "$USER_NAME" || true

echo "Installing the background service…"
sed -e "s#__USER__#$USER_NAME#g" -e "s#__DIR__#$DIR#g" "$DIR/deploy/zonerun.service" \
  | sudo tee /etc/systemd/system/zonerun.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now zonerun.service

echo "Setting the touch screen to open ZoneRun at login…"
chmod +x "$DIR/deploy/kiosk.sh"
LINE="$DIR/deploy/kiosk.sh &"
if [ -d "$HOME/.config/labwc" ] || command -v labwc >/dev/null; then
  mkdir -p "$HOME/.config/labwc"
  touch "$HOME/.config/labwc/autostart"
  grep -qF "$LINE" "$HOME/.config/labwc/autostart" || echo "$LINE" >> "$HOME/.config/labwc/autostart"
  echo "  added to ~/.config/labwc/autostart"
else
  echo "  labwc not found. Add this to your desktop's autostart: $LINE"
fi
"$DIR/deploy/launcher.sh"
"$DIR/deploy/usb_rule.sh"

echo
echo "Done. Reboot to start in full screen: sudo reboot"
echo "From your phone on the same Wi-Fi: http://$(hostname).local:8080"
