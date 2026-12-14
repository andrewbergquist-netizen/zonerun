"""Frames for the treadmill's motor board, which shows up over USB as
"ICON Fitness / ICON Generic HID" (vendor 0x213C, product 0x0002).

Written from the independent interoperability notes in keranm/strideApp
(protocol/FITPRO_PROTOCOL.md, Apache-2.0). ZoneRun only reads from the board:
it never writes speed, incline or mode, so it can't move the belt or deck.

Request:  [device][length][command][content...][checksum]
Response: [device][length][command][status][data...][checksum]
The checksum is the low byte of the sum of every byte before it.
"""
from __future__ import annotations

from dataclasses import dataclass

VENDOR_ID = 0x213C
PRODUCT_ID = 0x0002
REPORT_SIZE = 64

# devices
MAIN = 2
TREADMILL = 4

# commands (only the harmless ones; firmware update and bootloader are left out on purpose)
READ_WRITE_DATA = 2
DEVICE_INFO = 129
SYSTEM_INFO = 130
VERSION_INFO = 132
VERIFY_SECURITY = 144

# statuses
DONE = 2
SECURITY_BLOCK = 8

STATUS_NAMES = {0: "dev-not-supported", 1: "cmd-not-supported", 2: "done", 3: "in-progress",
                4: "failed", 5: "unknown-failure", 6: "unknown", 7: "unknown", 8: "security-block"}

MODES = {0: "unknown", 1: "idle", 2: "running", 3: "paused", 4: "results", 5: "debug", 6: "log",
         7: "maintenance", 8: "safety key out", 9: "demo", 10: "warm up", 11: "cool down",
         12: "asleep", 13: "resume", 14: "locked", 20: "pause override"}


@dataclass(frozen=True)
class Field:
    id: int
    name: str
    size: int
    scale: float = 1.0
    signed: bool = False


KPH = Field(0, "target_kph", 2, 0.01)
GRADE = Field(1, "target_grade", 2, 0.01, True)
DISTANCE = Field(6, "distance", 4)
MODE = Field(12, "mode", 1)
ACTUAL_KPH = Field(16, "actual_kph", 2, 0.01)
ACTUAL_INCLINE = Field(17, "actual_grade", 2, 0.01, True)
CURRENT_TIME = Field(20, "elapsed", 4)
MAX_GRADE = Field(27, "max_grade", 2, 0.01, True)
MIN_GRADE = Field(28, "min_grade", 2, 0.01, True)
MAX_KPH = Field(30, "max_kph", 2, 0.01)
MIN_KPH = Field(31, "min_kph", 2, 0.01)

LIVE_FIELDS = [KPH, GRADE, MODE, ACTUAL_KPH, ACTUAL_INCLINE]
LIMIT_FIELDS = [MAX_GRADE, MIN_GRADE, MAX_KPH, MIN_KPH]


def checksum(frame: bytes | bytearray, length: int) -> int:
    return sum(frame[: length - 1]) & 0xFF


def command(device: int, cmd: int, content: bytes = b"") -> bytes:
    length = len(content) + 4
    if length > REPORT_SIZE:
        raise ValueError("frame too long")
    frame = bytearray([device, length, cmd]) + bytearray(content) + b"\0"
    frame[-1] = checksum(frame, length)
    return bytes(frame)


def _section(fields: list[Field]) -> bytes:
    if not fields:
        return b"\0"
    count = max(f.id for f in fields) // 8 + 1
    masks = bytearray(count)
    for f in fields:
        masks[f.id // 8] |= 1 << (f.id % 8)
    return bytes([count]) + bytes(masks)


def read_fields(fields: list[Field], device: int = TREADMILL) -> bytes:
    """ReadWriteData with an empty write section: ask for values, change nothing."""
    return command(device, READ_WRITE_DATA, b"\0" + _section(sorted(fields, key=lambda f: f.id)))


def valid(frame: bytes) -> bool:
    if len(frame) < 4:
        return False
    length = frame[1]
    return 4 <= length <= len(frame) and frame[length - 1] == checksum(frame, length)


def trim(frame: bytes) -> bytes:
    """A HID read is always 64 bytes; the frame is the first `length` of them."""
    return frame[: frame[1]] if len(frame) >= 2 and 4 <= frame[1] <= len(frame) else frame


def status(frame: bytes) -> int | None:
    return frame[3] if valid(frame) and frame[1] >= 5 else None


def parse_fields(frame: bytes, fields: list[Field]) -> dict[str, float] | None:
    """Values from a ReadWriteData reply, in ascending field order."""
    if not valid(frame) or frame[1] < 5 or frame[3] != DONE:
        return None
    data = frame[4: frame[1] - 1]
    out: dict[str, float] = {}
    off = 0
    for f in sorted(fields, key=lambda f: f.id):
        if off + f.size > len(data):
            return None
        raw = int.from_bytes(data[off: off + f.size], "little", signed=f.signed)
        out[f.name] = round(raw * f.scale, 2) if f.scale != 1.0 else raw
        off += f.size
    return out


# ---- unlock -----------------------------------------------------------------
# A locked board answers every read with SECURITY_BLOCK. The console unlocks it
# with a hash of numbers the board reports about itself.

def _u32(b: bytes, off: int) -> int:
    return int.from_bytes(b[off: off + 4], "little")


def parse_device_info(frame: bytes) -> tuple[int, int] | None:
    """-> (software version, serial number)"""
    if not valid(frame) or frame[1] < 11:
        return None
    return frame[4], _u32(frame, 6)


def parse_system_info(frame: bytes) -> tuple[int, int] | None:
    """-> (model, part number)"""
    if not valid(frame) or frame[1] < 16:
        return None
    model, part = _u32(frame, 7), _u32(frame, 11)
    if part == 370357 and model == 39915:   # a production run whose part number needs fixing up
        part = 374677
    return model, part


def parse_version_info(frame: bytes) -> int | None:
    """-> master library version"""
    if not valid(frame) or frame[1] < 6:
        return None
    return frame[4]


def security_hash(serial: int, part: int, model: int) -> bytes:
    out = bytearray(32)
    for b in range(32):
        v = (b + 1) & 0xFF
        if (serial >> b) & 1:
            rot = ((part << 16) & 0xFFFFFFFF) | (part >> 16)
            p = (rot >> b) if b < 16 else (part >> b)
            v ^= p & 0xFF
        else:
            v ^= (v * (b + model)) & 0xFF
        out[b] = v
    return bytes(out)


def verify_security(hash32: bytes, master_library_version: int, device: int = MAIN) -> bytes:
    return command(device, VERIFY_SECURITY, hash32 + (8 * master_library_version).to_bytes(4, "little"))


def hexs(b: bytes) -> str:
    return " ".join(f"{x:02X}" for x in b)
