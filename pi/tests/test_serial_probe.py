import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("serial_probe", Path(__file__).parent.parent / "tools" / "serial_probe.py")
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)


def test_csafe_frame_roundtrip_and_stuffing():
    assert sp.csafe_frame([0x80]) == bytes([0xF1, 0x80, 0x80, 0xF2])
    f = sp.csafe_frame([0xA5, 0xF1])          # payload byte needing escape
    assert 0xF1 not in f[1:-1]
    assert sp.csafe_unframe(f) == [0xA5, 0xF1]
    assert sp.csafe_unframe(bytes([0xF1, 0x80, 0x00, 0xF2])) is None  # bad checksum
