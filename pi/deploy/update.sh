#!/bin/bash
# Pull the latest ZoneRun and restart it so the new code is live.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
git -C "$DIR" pull --ff-only
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"
sudo systemctl restart zonerun
echo "ZoneRun updated and restarted."
