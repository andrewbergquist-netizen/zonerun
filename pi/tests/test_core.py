from datetime import datetime, timezone

from zonerun.export import to_csv, to_tcx
from zonerun.heart_rate import parse_heart_rate
from zonerun.storage import Storage
from zonerun.workout import WorkoutEngine
from zonerun.zones import estimated_max_hr, zone_for, zone_table


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_parse_heart_rate_8_and_16_bit():
    assert parse_heart_rate(bytes([0x00, 72])) == 72
    assert parse_heart_rate(bytes([0x01, 0x2C, 0x01])) == 300
    assert parse_heart_rate(bytes([0x00])) is None


def test_zones():
    assert estimated_max_hr(40) == 180
    assert zone_for(100, 180).number == 1
    assert zone_for(120, 180).number == 2
    assert zone_for(150, 180).number == 3
    assert zone_for(170, 180).number == 5
    table = zone_table(180)
    assert table[0]["low"] == 0 and table[-1]["high"] is None


def test_engine_distance_zones_and_pause():
    clock = FakeClock()
    e = WorkoutEngine(clock=clock, wall_clock=lambda: datetime(2026, 12, 12, 12, tzinfo=timezone.utc))
    e.start(max_hr=180)
    e.set_speed(6.0)
    e.set_incline(2.0)
    for _ in range(600):           # 10 minutes at 6 mph, 150 bpm
        clock.t += 1
        e.tick(150, have_bpm=True)
    assert abs(e.distance_miles - 1.0) < 1e-6
    assert abs(e.elevation_feet - 105.6) < 1e-3
    assert e.zone_seconds[2] == 600
    e.pause()
    clock.t += 300                 # paused time doesn't count
    e.tick(150, have_bpm=True)
    e.resume()
    clock.t += 1
    e.tick(150, have_bpm=True)
    w = e.finish()
    assert w is not None
    assert abs(w.duration - 601) < 1e-6
    assert w.avg_bpm == 150 and w.max_bpm == 150


def test_engine_short_workout_not_saved_and_limits():
    clock = FakeClock()
    e = WorkoutEngine(clock=clock)
    e.set_speed(99)
    e.set_incline(-10)
    assert e.speed_mph == 12.5 and e.incline_pct == -3.0
    e.start(max_hr=180)
    clock.t += 10
    e.tick(None, have_bpm=True)
    assert e.finish() is None


def test_live_history_is_seconds_ago_and_trimmed():
    clock = FakeClock()
    e = WorkoutEngine(clock=clock)
    for i in range(200):
        clock.t += 1
        e.heart_rate(120 + i % 5)
    snap = e.snapshot()
    ages = [p[0] for p in snap["hr_history"]]
    assert min(ages) == 0 and max(ages) <= 125


def test_storage_and_exports(tmp_path):
    clock = FakeClock()
    e = WorkoutEngine(clock=clock, wall_clock=lambda: datetime(2026, 12, 12, 12, tzinfo=timezone.utc))
    e.start(max_hr=180)
    e.set_speed(5.0)
    for _ in range(120):
        clock.t += 1
        e.tick(140, have_bpm=True)
    w = e.finish()
    db = Storage(tmp_path / "z.db")
    wid = db.save(w)
    got = db.get(wid)
    assert got["avg_bpm"] == 140 and len(got["samples"]) == 120
    assert db.list()[0]["id"] == wid
    assert db.week_totals(datetime(2026, 12, 13, tzinfo=timezone.utc))["count"] == 1
    csv_text = to_csv(got)
    assert csv_text.splitlines()[0].startswith("seconds,heart_rate_bpm")
    tcx = to_tcx(got)
    assert "<HeartRateBpm><Value>140</Value></HeartRateBpm>" in tcx
    assert tcx.count("<Trackpoint>") == 120
    assert db.delete(wid) and db.get(wid) is None


def test_calories():
    from zonerun.calories import acsm_kcal_per_min, keytel_kcal_per_min, kcal_per_min, resting_kcal_per_min
    assert abs(acsm_kcal_per_min(6.0, 0, 70) - 12.5) < 0.1          # about 10 METs
    assert acsm_kcal_per_min(3.0, 10, 70) > acsm_kcal_per_min(3.0, 0, 70) * 1.8   # hills cost more
    assert acsm_kcal_per_min(3.0, -3, 70) == acsm_kcal_per_min(3.0, 0, 70)
    m = keytel_kcal_per_min(150, 80, 40, "male")
    f = keytel_kcal_per_min(150, 80, 40, "female")
    assert 12 < m < 16 and f < m and f < keytel_kcal_per_min(150, 80, 40, "") < m
    assert kcal_per_min(0, 0, 70, {"weight_kg": 70}) == resting_kcal_per_min(70)
    assert kcal_per_min(6, 0, 150, {"weight_kg": 70}) == acsm_kcal_per_min(6, 0, 70)


def test_engine_counts_calories():
    from zonerun.workout import WorkoutEngine
    t = [0.0]
    e = WorkoutEngine(clock=lambda: t[0])
    e.start(180, {"weight_kg": 70, "age": 40, "sex": "male"})
    e.set_speed(6.0)
    for _ in range(60):
        t[0] += 1
        e.tick()
    assert abs(e.calories - 12.5) < 0.2
    assert abs(e.finish().calories - 12.5) < 0.2
