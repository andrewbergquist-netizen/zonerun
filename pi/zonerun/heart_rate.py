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
    def __init__(self, saved_address: str | None = None, saved_name: str | None = None,
                 on_connected: Callable[[str, str | None], None] | None = None) -> None:
        super().__init__()
        self.address = saved_address
        self.device_name = saved_name
        self.on_connected = on_connected
        self._client = None
        self._wake = asyncio.Event()

    async def scan(self, seconds: float = 6.0) -> list[dict]:
        from bleak import BleakScanner

        prev = self.status
        self.status = "scanning"
        try:
            found = await BleakScanner.discover(timeout=seconds, service_uuids=[HR_SERVICE], return_adv=True)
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
        await self.disconnect()
        self.address = address
        self.device_name = name
        self._wake.set()

    async def disconnect(self) -> None:
        addr = self.address
        self.address = None
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass
        self.bpm = None
        self.status = "idle"
        if addr:
            self._wake.set()

    async def run(self) -> None:
        """Connect to the saved band and reconnect whenever it drops."""
        from bleak import BleakClient

        while True:
            if not self.address:
                self.status = "idle"
                self._wake.clear()
                await self._wake.wait()
                continue
            address = self.address
            self.status = "connecting"
            disconnected = asyncio.Event()
            try:
                client = BleakClient(address, disconnected_callback=lambda _c: disconnected.set(), timeout=15)
                await client.connect()
                if address != self.address:          # changed while connecting
                    await client.disconnect()
                    continue
                self._client = client
                self.status = "connected"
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
                # Wait until the band drops or the user picks another band.
                done, _ = await asyncio.wait(
                    [asyncio.create_task(disconnected.wait()), asyncio.create_task(self._wake.wait())],
                    return_when=asyncio.FIRST_COMPLETED)
                for t in _:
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
            if self.address:
                self.status = "connecting"
                await asyncio.sleep(3)   # band out of range or asleep: retry


class SimulatedHeartRate(HeartRateSource):
    """Fake band for development: drifts between zones once per second."""

    def __init__(self) -> None:
        super().__init__()
        self.status = "connected"
        self.device_name = "Simulated band"
        self.battery = 100

    async def scan(self, seconds: float = 6.0) -> list[dict]:
        return [{"address": "SIM", "name": "Simulated band", "rssi": -40}]

    async def run(self) -> None:
        t0 = time.monotonic()
        while True:
            t = time.monotonic() - t0
            bpm = 128 + 30 * math.sin(t / 45) + 10 * math.sin(t / 9) + random.uniform(-2, 2)
            self._emit(int(bpm))
            await asyncio.sleep(1)
