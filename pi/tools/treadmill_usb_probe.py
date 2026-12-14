#!/usr/bin/env python3
"""Check the treadmill's USB cable from the Pi and record what the board says.

    sudo systemctl stop zonerun        # only one program should talk to the board at a time
    .venv/bin/python tools/treadmill_usb_probe.py
    sudo systemctl start zonerun

Read-only: it asks for speed, incline and mode, and unlocks the board the way the console
does if the board asks. It never sets speed, incline or mode, so it can't move the belt.
Saves a log to ~/zonerun-captures/ that you can download from /captures.
"""
from __future__ import annotations

import os
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from zonerun import fitpro  # noqa: E402
from zonerun.treadmill import HidLink, Treadmill, find_hidraw, unlock  # noqa: E402

SECONDS = int(os.environ.get("SECONDS_TO_WATCH", "60"))


def main() -> int:
    out_root = Path(os.environ.get("ZONERUN_CAPTURES", Path.home() / "zonerun-captures"))
    out_root.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S") + "-treadmill-usb"
    log_path = out_root / f"{name}.log"
    log = open(log_path, "w")

    def say(*parts):
        line = " ".join(str(p) for p in parts)
        print(line)
        log.write(line + "\n")
        log.flush()

    path = find_hidraw()
    if not path:
        say("No treadmill board found on USB (looking for 213c:0002 'ICON Generic HID').")
        say("Check the adapter is plugged in, then run: lsusb | grep -i 213c")
        return 1
    say("Found the treadmill board at", path)
    try:
        link = HidLink(path)
    except PermissionError:
        say("No permission to open", path, "- run ./deploy/update.sh, then log out and back in (or reboot).")
        return 1

    def ask(label, frame, fields=None):
        reply = link.exchange(frame)
        st = fitpro.status(reply or b"")
        say(f"{label}: sent {fitpro.hexs(frame)}")
        say(f"{label}: got  {fitpro.hexs(reply) if reply else 'nothing'}"
            f"  status={fitpro.STATUS_NAMES.get(st, st)}")
        return reply, st

    _, st = ask("live", fitpro.read_fields(fitpro.LIVE_FIELDS))
    if st == fitpro.SECURITY_BLOCK:
        say("Board is locked. Unlocking the way the console does:", unlock(link))
    elif st is None:
        say("No answer to the first read. Trying the board's info command…")
    info = fitpro.parse_device_info(ask("device info", fitpro.command(fitpro.MAIN, fitpro.DEVICE_INFO))[0] or b"")
    if info:
        say(f"Board software version {info[0]} (serial read, not logged)")
    reply, st = ask("limits", fitpro.read_fields(fitpro.LIMIT_FIELDS))
    say("limits:", fitpro.parse_fields(reply or b"", fitpro.LIMIT_FIELDS))

    say(f"\nWatching for {SECONDS} seconds. Start the belt, change speed and incline, then stop it.")
    t = Treadmill()
    end = time.monotonic() + SECONDS
    last_line = None
    while time.monotonic() < end:
        reply = link.exchange(fitpro.read_fields(fitpro.LIVE_FIELDS))
        st = fitpro.status(reply or b"")
        if st == fitpro.SECURITY_BLOCK:
            say("locked again; unlocking:", unlock(link))
        values = fitpro.parse_fields(reply or b"", fitpro.LIVE_FIELDS)
        if values is None:
            line = f"no data ({fitpro.hexs(reply) if reply else 'nothing'})"
        else:
            r = t.reading(values)
            line = (f"{r['speed_mph']:5.2f} mph  {r['incline_pct']:5.1f} %  "
                    f"mode={fitpro.MODES.get(values['mode'], values['mode'])}  raw={values}")
        if line != last_line:
            say(time.strftime("%H:%M:%S"), line)
            last_line = line
        time.sleep(0.5)
    link.close()
    log.close()

    tar_path = out_root / f"{name}.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(log_path, arcname=log_path.name)
    print(f"\nSaved {tar_path}. Download it from http://{os.uname().nodename}.local:8080/captures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
