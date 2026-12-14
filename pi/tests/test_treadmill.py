from zonerun import fitpro
from zonerun.server import ZoneRun
from zonerun.treadmill import Treadmill, find_hidraw


def test_frames_match_the_published_examples():
    both = fitpro.read_fields([fitpro.ACTUAL_INCLINE, fitpro.ACTUAL_KPH])
    assert fitpro.hexs(both) == "04 09 02 00 03 00 00 03 15"
    assert fitpro.hexs(fitpro.read_fields([fitpro.ACTUAL_KPH])) == "04 09 02 00 03 00 00 01 13"
    reply = bytes.fromhex("04 07 02 02 00 00 0F") + bytes(57)        # a 64-byte HID read
    assert fitpro.parse_fields(fitpro.trim(reply), [fitpro.ACTUAL_KPH]) == {"actual_kph": 0}
    assert fitpro.status(bytes.fromhex("04 05 02 08 13")) == fitpro.SECURITY_BLOCK
    assert not fitpro.valid(bytes.fromhex("04 07 02 02 00 00 0E"))


def test_values_decode_signed_grade_and_speed():
    fields = [fitpro.ACTUAL_KPH, fitpro.ACTUAL_INCLINE]
    data = (965).to_bytes(2, "little") + (-300).to_bytes(2, "little", signed=True)
    frame = bytearray([4, 4 + 1 + len(data) + 1 - 1 + 1, 2, 2]) + data + b"\0"
    frame[1] = len(frame)
    frame[-1] = fitpro.checksum(frame, len(frame))
    assert fitpro.parse_fields(bytes(frame), fields) == {"actual_kph": 9.65, "actual_grade": -3.0}


def test_security_hash_is_32_bytes_and_stable():
    h = fitpro.security_hash(0x12345678, 400000, 40000)
    assert len(h) == 32 and h == fitpro.security_hash(0x12345678, 400000, 40000)
    frame = fitpro.verify_security(h, 84)
    assert frame[1] == 40 and frame[2] == fitpro.VERIFY_SECURITY and fitpro.valid(frame)


def test_find_hidraw(tmp_path):
    for name, hid in (("hidraw0", "0003:0000046D:0000C52B"), ("hidraw1", "0003:0000213C:00000002")):
        d = tmp_path / name / "device"
        d.mkdir(parents=True)
        (d / "uevent").write_text(f"DRIVER=hid-generic\nHID_ID={hid}\nHID_NAME=x\n")
    assert find_hidraw(str(tmp_path)) == "/dev/hidraw1"
    assert find_hidraw(str(tmp_path / "missing")) is None


def test_target_speed_used_until_actual_speed_moves():
    t = Treadmill()
    r = t.reading({"target_kph": 9.66, "target_grade": 1.0, "mode": 2, "actual_kph": 0, "actual_grade": 1.0})
    assert r["speed_mph"] == 6.0 and r["incline_pct"] == 1.0
    assert t.reading({"target_kph": 9.66, "mode": 1, "actual_kph": 0, "actual_grade": 0})["speed_mph"] == 0
    t.reading({"target_kph": 9.66, "mode": 2, "actual_kph": 8.05, "actual_grade": 0})
    assert t.reading({"target_kph": 9.66, "mode": 2, "actual_kph": 0, "actual_grade": 0})["speed_mph"] == 0


class FakeTreadmill:
    def __init__(self):
        self.speed = 0.0

    def info(self):
        return {"status": "connected", "mode": "running", "speed_mph": self.speed, "incline_pct": 2.0}


def test_belt_starts_pauses_and_resumes_the_workout(tmp_path):
    zr = ZoneRun(tmp_path, simulate=True)
    zr.treadmill = FakeTreadmill()
    zr.follow_treadmill(now=0)
    assert zr.engine.state == "idle"
    zr.treadmill.speed = 5.0
    zr.follow_treadmill(now=1)
    assert zr.engine.state == "running" and zr.engine.speed_mph == 5.0 and zr.engine.incline_pct == 2.0
    zr.treadmill.speed = 0.0
    zr.follow_treadmill(now=2)
    assert zr.engine.state == "running"
    zr.follow_treadmill(now=8)
    assert zr.engine.state == "paused"
    zr.treadmill.speed = 4.0
    zr.follow_treadmill(now=9)
    assert zr.engine.state == "running"
    # After End, walking on the belt doesn't start a new workout until the belt has stopped.
    zr.engine.discard()
    zr._wait_for_belt_stop = True
    zr.follow_treadmill(now=10)
    assert zr.engine.state == "idle"
    zr.treadmill.speed = 0.0
    zr.follow_treadmill(now=11)
    zr.treadmill.speed = 3.0
    zr.follow_treadmill(now=12)
    assert zr.engine.state == "running"
