"""Heart rate from any standard Bluetooth heart rate band (service 0x180D),
including Bluetooth Orangetheory bands, using BlueZ through `bleak`.

A `SimulatedHeartRate` source is included for trying the UI without a band.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from typing import Callable

log = logging.getLogger(__name__)

HR_SERVICE = "0000180d-0000-1000-8000-00805f9b34fb"
HR_MEASUREMENT = "00002a37-0000-1000-8000-00805f9b34fb"
BATTERY_LEVEL = "00002a19-0000-1000-8000-00805f9b34fb"


def parse_heart_rate(data: bytes | bytearray) -> int | None:
    """Parse a Heart Rate Measurement value (Bluetooth SIG characteristic 0x2A37)."""
    if len(data) < 2:
        return None
    if data[0] & 0x01:  # 16-bit value
        if len(data) < 3:
            return None
        return data[1] | (data[2] << 8)
    return data[1]


class HeartRateSource:
    """Common interface: a status dict and a callback per reading."""

    def __init__(self) -> None:
        self.on_reading: Callable[[int], None] | None = None
        self.bpm: int | None = None
        self.last_reading: float | None = None   # time.monotonic()
        self.status = "idle"                     # idle | scanning | connecting | connected | unavailable
        self.device_name: str | None = None
        self.battery: int | None = None

    def _emit(self, bpm: int) -> None:
        self.bpm = bpm
        self.last_reading = time.monotonic()
        if self.on_reading:
            self.on_reading(bpm)

    def fresh_bpm(self, stale_after: float = 5.0) -> int | None:
        if self.bpm is None or self.last_reading is None:
            return None
        return self.bpm if time.monotonic() - self.last_reading < stale_after else None

    def info(self) -> dict:
        return {"status": self.status, "name": self.device_name, "battery": self.battery}

    async def scan(self, seconds: float = 6.0) -> list[dict]:
        return []

    async def connect(self, address: str, name: str | None = None) -> None: ...

    async def disconnect(self) -> None: ...

    async def run(self) -> None:
        """Background task: keep connected to the saved band."""


class BleHeartRate(HeartRateSource):
    """Connects to one band at a time.

    When no band is connected, it scans every few seconds for any *known* band
    (one assigned to a person) and connects to the strongest one it hears, so
    whoever puts on their band is picked up automatically. During a workout the
    current band is pinned: if it drops, only that band is reconnected.
    """

    SCAN_EVERY = 6.0        # seconds between background scans when idle
    SCAN_FOR = 4.0          # length of each background scan
    GIVE_UP_AFTER = 3       # failed reconnects before going back to scanning (when not pinned)

    def __init__(self, on_connected: Callable[[str, str | None], None] | None = None,
                 known_bands: Callable[[], dict[str, str | None]] = dict,
                 pinned: Callable[[], bool] = lambda: False,
                 on_unknown_bands: Callable[[list[dict]], None] | None = None) -> None:
        super().__init__()
        self.on_connected = on_connected
        self.on_unknown_bands = on_unknown_bands
        self.known_bands = known_bands
        self.pinned = pinned
        self.address: str | None = None
        self._client = None
        self._wake = asyncio.Event()
        self._scan_lock = asyncio.Lock()

    async def _discover(self, seconds: float) -> dict:
        from bleak import BleakScanner

        async with self._scan_lock:
            return await BleakScanner.discover(timeout=seconds, service_uuids=[HR_SERVICE], return_adv=True)

    async def scan(self, seconds: float = 6.0) -> list[dict]:
        prev = self.status
        self.status = "scanning"
        try:
            found = await self._discover(seconds)
        except Exception as e:  # BlueZ off, adapter missing
            log.warning("scan failed: %s", e)
            self.status = "unavailable"
            return []
        finally:
            if self.status == "scanning":
                self.status = prev if prev != "scanning" else "idle"
        results = []
        for address, (device, adv) in found.items():
            results.append({"address": address, "name": device.name or adv.local_name or "Heart rate monitor",
                            "rssi": adv.rssi})
        results.sort(key=lambda d: -(d["rssi"] or -999))
        return results

    async def connect(self, address: str, name: str | None = None) -> None:
        await self._drop()
        self.address = address
        self.device_name = name
        self._wake.set()

    async def disconnect(self) -> None:
        await self._drop()
        self.address = None
        self.status = "idle"
        self._wake.set()

    async def _drop(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass
        self.bpm = None

    async def _auto_pick(self) -> None:
        """Background scan for any known band; connect to the strongest."""
        known = self.known_bands()
        try:
            found = await self._discover(self.SCAN_FOR)
        except Exception as e:
            log.debug("background scan failed: %s", e)
            return
        unknown = [{"address": addr, "name": d.name or adv.local_name or "Heart rate monitor", "rssi": adv.rssi}
                   for addr, (d, adv) in found.items() if addr not in known]
        if unknown and self.on_unknown_bands:
            self.on_unknown_bands(unknown)
        nearby = [(adv.rssi or -999, addr) for addr, (_d, adv) in found.items() if addr in known]
        if nearby and not self.address:
            _rssi, addr = max(nearby)
            self.address, self.device_name = addr, known[addr]
            log.info("found known band %s (%s)", addr, known[addr])

    async def run(self) -> None:
        from bleak import BleakClient

        failures = 0
        while True:
            if not self.address:
                self.status = "idle"
                self._wake.clear()
                await self._auto_pick()
                if not self.address:
                    try:
                        await asyncio.wait_for(self._wake.wait(), timeout=self.SCAN_EVERY)
                    except asyncio.TimeoutError:
                        pass
                    continue
            address = self.address
            self.status = "connecting"
            disconnected = asyncio.Event()
            try:
                async with self._scan_lock:
                    client = BleakClient(address, disconnected_callback=lambda _c: disconnected.set(), timeout=15)
                    await client.connect()
                if address != self.address:          # changed while connecting
                    await client.disconnect()
                    continue
                self._client = client
                self.status = "connected"
                failures = 0
                if self.on_connected:
                    self.on_connected(address, self.device_name)
                try:
                    raw = await client.read_gatt_char(BATTERY_LEVEL)
                    self.battery = raw[0] if raw else None
                except Exception:
                    self.battery = None

                def handle(_sender, data: bytearray) -> None:
                    value = parse_heart_rate(data)
                    if value:
                        self._emit(value)

                await client.start_notify(HR_MEASUREMENT, handle)
                self._wake.clear()
                waiters = [asyncio.create_task(disconnected.wait()), asyncio.create_task(self._wake.wait())]
                _done, pending = await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
            except Exception as e:
                log.info("band connection failed: %s", e)
            finally:
                if self._client is not None:
                    try:
                        await self._client.disconnect()
                    except Exception:
                        pass
                    self._client = None
                self.bpm = None
            if self.address == address:
                # Band dropped or out of range. Keep trying it during a workout; otherwise
                # give up after a few tries so someone else's band can be picked up.
                failures = 0 if self.pinned() else failures + 1
                if failures >= self.GIVE_UP_AFTER:
                    self.address = None
                    failures = 0
                    continue
                self.status = "connecting"
                await asyncio.sleep(2)


class SimulatedHeartRate(HeartRateSource):
    """Fake bands for development: drifts between zones once per second."""

    BANDS = {"SIM:01": "OTbeat Core 1001 (simulated)", "SIM:02": "OTbeat Burn 2002 (simulated)"}

    def __init__(self, on_connected: Callable[[str, str | None], None] | None = None,
                 on_unknown_bands: Callable[[list[dict]], None] | None = None,
                 known_bands: Callable[[], dict[str, str | None]] = dict) -> None:
        super().__init__()
        self.on_connected = on_connected
        self.on_unknown_bands = on_unknown_bands
        self.known_bands = known_bands
        self.address = "SIM:01"
        self.status = "connected"
        self.device_name = self.BANDS[self.address]
        self.battery = 100

    async def scan(self, seconds: float = 6.0) -> list[dict]:
        return [{"address": a, "name": n, "rssi": -40 - i * 10} for i, (a, n) in enumerate(self.BANDS.items())]

    async def connect(self, address: str, name: str | None = None) -> None:
        self.address, self.device_name, self.status = address, name or self.BANDS.get(address), "connected"
        if self.on_connected:
            self.on_connected(address, self.device_name)

    async def disconnect(self) -> None:
        self.address, self.status, self.bpm = None, "idle", None

    async def run(self) -> None:
        t0 = time.monotonic()
        if self.on_connected:
            self.on_connected(self.address, self.device_name)
        while True:
            t = time.monotonic() - t0
            if self.on_unknown_bands and int(t) % 5 == 0:   # pretend to hear bands nearby
                known = self.known_bands()
                new = [{"address": a, "name": n, "rssi": -50} for a, n in self.BANDS.items() if a not in known]
                if new:
                    self.on_unknown_bands(new)
            if self.status != "connected":
                await asyncio.sleep(1)
                continue
            bpm = 128 + 30 * math.sin(t / 45) + 10 * math.sin(t / 9) + random.uniform(-2, 2)
            self._emit(int(bpm))
            await asyncio.sleep(1)
