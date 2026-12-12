#!/bin/sh
# Opens the ZoneRun screen full screen once the server answers.
URL="http://localhost:8080"
for i in $(seq 1 60); do
  curl -sf "$URL/api/state" >/dev/null && break
  sleep 1
done
BROWSER=$(command -v chromium || command -v chromium-browser)
exec "$BROWSER" --kiosk --noerrdialogs --disable-infobars --no-first-run \
  --password-store=basic --disable-pinch --overscroll-history-navigation=0 \
  --disable-features=Translate --app="$URL"
