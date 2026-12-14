#!/bin/bash
# Install the USB permission rule for the treadmill cable and make sure we're in plugdev.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
sudo install -m 644 "$DIR/deploy/99-zonerun-treadmill.rules" /etc/udev/rules.d/99-zonerun-treadmill.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=hidraw || true
sudo usermod -aG plugdev "$(whoami)" || true
echo "  treadmill USB permission rule installed"
