#!/bin/bash
# Collect what the old studio tablet knows about the treadmill link, over ADB.
#
#   ./tools/tablet_probe.sh usb            tablet plugged into the Pi by USB (first time)
#   ./tools/tablet_probe.sh wifi <ip>      tablet back on the treadmill cable, reached over Wi-Fi
#
# Read-only: it lists apps, copies any treadmill-related app files, and records
# USB and system logs. It doesn't change or delete anything on the tablet.
set -uo pipefail

OUT_ROOT="$HOME/zonerun-captures"
DIR="$OUT_ROOT/$(date +%Y%m%d-%H%M%S)-tablet"
PATTERN='orange|otf|otbeat|ifit|icon|freemotion|treadmill|fitness|wolf|equipment|console'

command -v adb >/dev/null || { echo "Installing adb…"; sudo apt-get install -y adb >/dev/null; }

collect() {
  mkdir -p "$DIR/apks"
  echo "Saving to $DIR"
  adb shell getprop > "$DIR/getprop.txt"
  echo "Android $(adb shell getprop ro.build.version.release | tr -d '\r'), model $(adb shell getprop ro.product.model | tr -d '\r')"
  adb shell pm list packages -f > "$DIR/packages.txt"
  adb shell pm list packages -d > "$DIR/packages-disabled.txt"
  adb shell dumpsys usb > "$DIR/dumpsys-usb.txt" 2>&1
  adb shell ls -l /dev/bus/usb /dev/ttyUSB* /dev/ttyACM* /dev/ttyMT* /dev/ttyS* > "$DIR/devices.txt" 2>&1
  adb shell cat /sys/kernel/debug/usb/devices > "$DIR/usb-devices.txt" 2>&1
  adb logcat -d -v time > "$DIR/logcat.txt" 2>&1

  echo "Treadmill-related apps:"
  grep -i -E "$PATTERN" "$DIR/packages.txt" | tee "$DIR/matches.txt" | sed 's/^/  /'
  while IFS= read -r line; do
    apk="${line#package:}"; apk="${apk%=*}"; pkg="${line##*=}"
    adb pull "$apk" "$DIR/apks/$pkg.apk" >/dev/null 2>&1 && echo "  copied $pkg"
    adb shell dumpsys package "$pkg" > "$DIR/apks/$pkg-info.txt" 2>&1
  done < "$DIR/matches.txt"

  if [ "${LIVE:-0}" = "1" ]; then
    echo; echo "Recording 60 seconds of log with the treadmill on. Start the belt and change speed now…"
    timeout 60 adb logcat -v time > "$DIR/logcat-live.txt" 2>&1
  fi
  adb shell dumpsys usb > "$DIR/dumpsys-usb-after.txt" 2>&1

  tar -czf "$DIR.tar.gz" -C "$OUT_ROOT" "$(basename "$DIR")"
  echo; echo "Done: $DIR.tar.gz"
  echo "Download it from http://$(hostname).local:8080/captures and send it over."
}

case "${1:-}" in
  usb)
    echo "Waiting for the tablet over USB (accept the 'Allow USB debugging' prompt on the tablet)…"
    adb wait-for-device
    IP=$(adb shell ip -4 addr show wlan0 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1 | tr -d '\r')
    adb tcpip 5555 >/dev/null && sleep 2
    collect
    echo
    echo "Wi-Fi debugging is on until the tablet restarts. Now unplug the tablet from the Pi,"
    echo "plug it back into the treadmill cable, then run:"
    echo "  ./tools/tablet_probe.sh wifi ${IP:-<tablet-ip>}"
    ;;
  wifi)
    [ -n "${2:-}" ] || { echo "Usage: $0 wifi <tablet-ip>"; exit 1; }
    adb connect "$2:5555" && sleep 1 && LIVE=1 collect
    ;;
  *) echo "Usage: $0 usb | wifi <tablet-ip>"; exit 1 ;;
esac
