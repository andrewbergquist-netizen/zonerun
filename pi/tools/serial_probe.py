#!/usr/bin/env python3
"""Probe the treadmill's RJ45 data jack through a USB serial adapter.

Read-only: it listens, and with --csafe it sends only CSAFE "get" requests
(status, version, speed, incline, distance). Nothing here can start, stop or
change the belt.

    python3 tools/serial_probe.py                 # list adapters
    python3 tools/serial_probe.py --listen        # passive listen at common speeds
    python3 tools/serial_probe.py --csafe         # also ask CSAFE questions at common speeds

Results are saved to ~/zonerun-captures/<time>-serial-probe.tar.gz, downloadable from
http://<pi-name>.local:8080/captures.
"""

from __future__ import annotations

import argparse
import glob
import io
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

BAUDS = [9600, 19200, 38400, 57600, 115200, 4800, 2400]

# ---- CSAFE framing (standard frame: F1, payload, checksum, F2; F0–F3 escaped with F3) ----
EXT_START, STD_START, STOP, STUFF = 0xF0, 0xF1, 0xF2, 0xF3

CSAFE_GETS = {
    "GetStatus": [0x80],
    "GetVersion": [0x91],
    "GetSerial": [0x94],
    "GetOdometer": [0x9B],
    "GetTWork": [0xA0],
    "GetHorizontal (distance)": [0xA1],
    "GetSpeed": [0xA5],
    "GetGrade (incline)": [0xA8],
    "GetHeartRate": [0xB0],
}


def csafe_frame(payload: list[int]) -> bytes:
    checksum = 0
    for b in payload:
        checksum ^= b
    body = []
    for b in payload + [checksum]:
        if EXT_START <= b <= STUFF:
            body += [STUFF, b - EXT_START]
        else:
            body.append(b)
    return bytes([STD_START] + body + [STOP])


def csafe_unframe(frame: bytes) -> list[int] | None:
    """Returns the payload of a standard frame if the checksum matches, else None."""
    if len(frame) < 3 or frame[0] != STD_START or frame[-1] != STOP:
        return None
    out, i, raw = [], 0, frame[1:-1]
    while i < len(raw):
        if raw[i] == STUFF and i + 1 < len(raw):
            out.append(EXT_START + raw[i + 1])
            i += 2
        else:
            out.append(raw[i])
            i += 1
    if not out:
        return None
    *payload, checksum = out
    x = 0
    for b in payload:
        x ^= b
    return payload if x == checksum else None


def hexdump(data: bytes) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        hexs = " ".join(f"{b:02x}" for b in chunk)
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{i:06x}  {hexs:<47}  {text}")
    return "\n".join(lines)


def listen(port, seconds: float) -> bytes:
    port.reset_input_buffer()
    end, buf = time.time() + seconds, bytearray()
    while time.time() < end:
        buf += port.read(256)
    return bytes(buf)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="serial device, e.g. /dev/ttyUSB0 (default: first found)")
    ap.add_argument("--listen", action="store_true", help="listen passively at each speed")
    ap.add_argument("--csafe", action="store_true", help="also send read-only CSAFE requests")
    ap.add_argument("--seconds", type=float, default=6, help="listen time per speed")
    ap.add_argument("--baud", type=int, action="append", help="only these speeds")
    args = ap.parse_args()

    ports = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
    if not args.listen and not args.csafe:
        print("Serial adapters found:", ", ".join(ports) or "none (is the adapter plugged in?)")
        print("Next: python3 tools/serial_probe.py --listen --csafe")
        return
    try:
        import serial  # pyserial
    except ImportError:
        sys.exit("pyserial missing: run ./deploy/update.sh first")
    dev = args.port or (ports[0] if ports else None)
    if not dev:
        sys.exit("No USB serial adapter found.")

    log = io.StringIO()
    def out(s=""):
        print(s)
        log.write(s + "\n")

    out(f"ZoneRun serial probe {datetime.now().isoformat(timespec='seconds')} on {dev}")
    out("Have the treadmill ON. Walk with the belt running during the probe if you can, changing speed once or twice.")
    raw_files: dict[str, bytes] = {}
    for baud in args.baud or BAUDS:
        with serial.Serial(dev, baud, timeout=0.2) as port:
            out(f"\n=== {baud} baud, 8N1 ===")
            if args.listen:
                data = listen(port, args.seconds)
                raw_files[f"listen-{baud}.bin"] = data
                out(f"listen: {len(data)} bytes")
                if data:
                    out(hexdump(data[:512]))
            if args.csafe:
                for name, payload in CSAFE_GETS.items():
                    frame = csafe_frame(payload)
                    port.reset_input_buffer()
                    port.write(frame)
                    reply = listen(port, 0.6)
                    raw_files[f"csafe-{baud}-{payload[0]:02x}.bin"] = reply
                    decoded = csafe_unframe(reply) if reply else None
                    out(f"  {name:<26} sent {frame.hex(' ')}  got {reply.hex(' ') or '-'}"
                        + ("  <-- valid CSAFE reply!" if decoded is not None else ""))

    folder = Path.home() / "zonerun-captures"
    folder.mkdir(exist_ok=True)
    name = datetime.now().strftime("%Y%m%d-%H%M%S") + "-serial-probe.tar.gz"
    with tarfile.open(folder / name, "w:gz") as tar:
        for fname, data in {"probe.txt": log.getvalue().encode(), **raw_files}.items():
            info = tarfile.TarInfo(fname)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    print(f"\nSaved {folder / name}. Download it from http://<pi-name>.local:8080/captures and send it over.")


if __name__ == "__main__":
    main()
