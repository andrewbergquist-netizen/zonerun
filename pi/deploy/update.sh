#!/bin/bash
# Pull the latest ZoneRun and restart it so the new code is live.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
git -C "$DIR" pull --ff-only
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"
sudo usermod -aG dialout "$(whoami)" || true   # serial adapters for the treadmill probe
"$DIR/deploy/launcher.sh"
"$DIR/deploy/usb_rule.sh"
sudo systemctl restart zonerun
echo "ZoneRun updated and restarted."
