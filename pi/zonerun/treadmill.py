"""Live speed and incline from the treadmill's motor board over USB.

The board's USB cable (the one that used to go into the studio tablet) plugs into
the Pi and appears as /dev/hidrawN. ZoneRun polls it a few times a second and
only ever reads. See fitpro.py for the frames.
"""
from __future__ import annotations

import asyncio
import logging
import os
import select
import time
from pathlib import Path
from typing import Callable

from . import fitpro

log = logging.getLogger("zonerun.treadmill")
KPH_TO_MPH = 1 / 1.609344
POLL_EVERY = 0.5      # seconds
LOOK_EVERY = 1.0      # seconds between looks for the USB device (reconnect quickly after a dropout)
UNLOCK_EVERY = 10.0   # don't retry the unlock faster than this


def find_hidraw(sys_root: str = "/sys/class/hidraw") -> str | None:
    """The /dev/hidrawN whose USB ids match the treadmill board."""
    want = f"{fitpro.VENDOR_ID:08X}:{fitpro.PRODUCT_ID:08X}"
    root = Path(sys_root)
    if not root.exists():
        return None
    for dev in sorted(root.iterdir()):
        try:
            uevent = (dev / "device" / "uevent").read_text()
        except OSError:
            continue
        for line in uevent.splitlines():
            if line.startswith("HID_ID=") and line.upper().endswith(want):
                return f"/dev/{dev.name}"
    return None


class HidLink:
    """Blocking request/response over a hidraw node. Use from one thread."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass

    def _drain(self) -> None:
        while select.select([self.fd], [], [], 0)[0]:
            try:
                if not os.read(self.fd, 64):
                    break
            except BlockingIOError:
                break

    def exchange(self, frame: bytes, timeout: float = 1.0) -> bytes | None:
        self._drain()
        # Leading 0 = "no report id"; the kernel strips it and sends the 64-byte report.
        os.write(self.fd, b"\0" + frame.ljust(fitpro.REPORT_SIZE, b"\0"))
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            if not select.select([self.fd], [], [], left)[0]:
                break
            try:
                raw = os.read(self.fd, 64)
            except BlockingIOError:
                continue
            reply = fitpro.trim(raw)
            if fitpro.valid(reply) and reply[2] == frame[2]:
                return reply
        return None


def unlock(link: HidLink) -> str:
    """Do what the console does when the board says it's locked. Returns what happened."""
    info = fitpro.parse_device_info(link.exchange(fitpro.command(fitpro.MAIN, fitpro.DEVICE_INFO)) or b"")
    if not info:
        return "no device info"
    software, serial = info
    if software <= 75:
        return f"not needed (software {software})"
    sysinfo = fitpro.parse_system_info(
        link.exchange(fitpro.command(fitpro.MAIN, fitpro.SYSTEM_INFO, b"\0\0")) or b"")
    mlv = fitpro.parse_version_info(
        link.exchange(fitpro.command(fitpro.MAIN, fitpro.VERSION_INFO, b"\0\0")) or b"")
    if not sysinfo or mlv is None:
        return "no system or version info"
    model, part = sysinfo
    reply = link.exchange(fitpro.verify_security(fitpro.security_hash(serial, part, model), mlv))
    st = fitpro.status(reply or b"")
    return "unlocked" if st == fitpro.DONE else f"refused ({fitpro.STATUS_NAMES.get(st, st)})"


class Treadmill:
    """Finds the board, keeps polling it, and hands each reading to `on_reading`."""

    def __init__(self, on_reading: Callable[[dict], None] | None = None) -> None:
        self.on_reading = on_reading
        self.status = "not found"     # not found | connected | locked | no answer | no permission
        self.path: str | None = None
        self.last: dict | None = None
        self.last_time = 0.0
        self.limits: dict | None = None
        self._belt_seen_moving = False

    def info(self) -> dict:
        fresh = self.last if self.last and time.monotonic() - self.last_time < 3 else None
        return {"status": self.status if fresh or self.status != "connected" else "no answer",
                "mode": fitpro.MODES.get(fresh["mode"], f"mode {fresh['mode']}") if fresh else None,
                "speed_mph": fresh["speed_mph"] if fresh else None,
                "incline_pct": fresh["incline_pct"] if fresh else None}

    @property
    def live(self) -> bool:
        return self.info()["speed_mph"] is not None

    def reading(self, values: dict) -> dict:
        """Turn raw board values into what the app shows.

        Some boards report 0 for the actual-speed field even while the belt moves, so use the
        target speed until the actual one has shown motion at least once.
        """
        actual = values.get("actual_kph", 0)
        if actual > 0:
            self._belt_seen_moving = True
        running = values.get("mode") in (2, 10, 11, 13)
        kph = actual if self._belt_seen_moving else (values.get("target_kph", 0) if running else 0)
        grade = values.get("actual_grade", values.get("target_grade", 0))
        return {"speed_mph": round(kph * KPH_TO_MPH, 2), "incline_pct": round(grade, 1),
                "mode": values.get("mode"), "raw": values}

    def _session(self, path: str) -> None:
        """Runs in a worker thread until the link drops."""
        link = HidLink(path)
        last_unlock = 0.0
        misses = 0
        try:
            self.limits = fitpro.parse_fields(link.exchange(fitpro.read_fields(fitpro.LIMIT_FIELDS)) or b"",
                                              fitpro.LIMIT_FIELDS)
            while True:
                reply = link.exchange(fitpro.read_fields(fitpro.LIVE_FIELDS))
                st = fitpro.status(reply or b"")
                if st == fitpro.SECURITY_BLOCK:
                    self.status = "locked"
                    if time.monotonic() - last_unlock > UNLOCK_EVERY:
                        last_unlock = time.monotonic()
                        log.info("treadmill board is locked; unlocking: %s", unlock(link))
                elif st == fitpro.DONE:
                    values = fitpro.parse_fields(reply, fitpro.LIVE_FIELDS)
                    if values is None:
                        misses += 1
                        log.warning("treadmill reply didn't parse: %s", reply.hex())
                    else:
                        misses = 0
                        self.status = "connected"
                        self.last = self.reading(values)
                        self.last_time = time.monotonic()
                        if self.on_reading:
                            self.on_reading(self.last)
                else:
                    misses += 1
                    log.warning("treadmill reply status %s: %s", fitpro.STATUS_NAMES.get(st, st),
                                (reply or b"").hex() or "nothing")
                if misses >= 10:
                    log.warning("treadmill stopped answering; reconnecting")
                    self.status = "no answer"
                    return
                time.sleep(POLL_EVERY)
        finally:
            link.close()

    async def run(self) -> None:
        while True:
            path = find_hidraw()
            self.path = path
            if not path:
                self.status = "not found"
                await asyncio.sleep(LOOK_EVERY)
                continue
            try:
                await asyncio.to_thread(self._session, path)
            except PermissionError:
                self.status = "no permission"
                log.warning("can't open %s: run deploy/update.sh to add the USB permission rule", path)
            except OSError as e:
                self.status = "not found"
                log.warning("treadmill link dropped (USB disconnect?): %s", e)
            await asyncio.sleep(LOOK_EVERY)
