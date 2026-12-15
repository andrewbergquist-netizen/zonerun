"""The workout engine: time, speed and incline set to match the console,
computed distance and elevation, and heart rate zone time.

Pure logic with an injectable clock, so it is easy to test.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from .calories import kcal_per_min
from .plans import PlanRunner
from .zones import zone_for

MAX_SPEED_MPH = 12.5
MIN_INCLINE = -3.0
MAX_INCLINE = 15.0
HISTORY_WINDOW = 120.0  # seconds shown on the live graph


@dataclass
class Sample:
    t: float               # active seconds since start
    bpm: int | None
    speed_mph: float
    incline_pct: float


@dataclass
class FinishedWorkout:
    start: datetime
    end: datetime
    duration: float
    distance_miles: float
    elevation_feet: float
    avg_bpm: int | None
    max_bpm: int | None
    zone_seconds: list[float]
    max_hr: int
    calories: float = 0.0
    plan_name: str | None = None
    samples: list[Sample] = field(default_factory=list)


class WorkoutEngine:
    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.clock = clock
        self.wall_clock = wall_clock
        self.state = "idle"          # idle | running | paused
        self.speed_mph = 0.0
        self.incline_pct = 0.0
        self.max_hr = 180
        self.body: dict = {}         # weight_kg, age, sex of whoever is running
        self.plan: PlanRunner | None = None   # the planned workout, if one was picked
        self.bpm: int | None = None
        # rolling (monotonic time, value) pairs for the live graph
        self.recent_hr: deque[tuple[float, int]] = deque()
        self.recent_speed: deque[tuple[float, float]] = deque()
        self._reset_totals()

    def _reset_totals(self) -> None:
        self.start_wall: datetime | None = None
        self.elapsed = 0.0
        self.distance_miles = 0.0
        self.elevation_feet = 0.0
        self.zone_seconds = [0.0] * 5
        self.calories = 0.0
        self.samples: list[Sample] = []
        self._bpm_total = 0
        self._bpm_count = 0
        self._bpm_max = 0
        self._last_tick: float | None = None

    # ---- controls -------------------------------------------------------

    def set_speed(self, mph: float) -> None:
        self.speed_mph = round(min(max(mph, 0.0), MAX_SPEED_MPH), 1)
        if self.state != "idle":
            self._record_speed(self.clock())

    def set_incline(self, pct: float) -> None:
        self.incline_pct = round(min(max(pct, MIN_INCLINE), MAX_INCLINE) * 2) / 2

    def start(self, max_hr: int, body: dict | None = None) -> None:
        if self.state != "idle":
            return
        self._reset_totals()
        self.recent_speed.clear()
        self.max_hr = max_hr
        self.body = body or {}
        self.start_wall = self.wall_clock()
        self.state = "running"
        self._last_tick = self.clock()
        self._record_speed(self._last_tick)

    def pause(self) -> None:
        if self.state == "running":
            self.tick()
            self.state = "paused"
            self._last_tick = None

    def resume(self) -> None:
        if self.state == "paused":
            self.state = "running"
            self._last_tick = self.clock()

    def finish(self) -> FinishedWorkout | None:
        """Ends the workout. Returns it for saving, or None if under 30 seconds."""
        if self.state == "idle":
            return None
        if self.state == "running":
            self.tick()
        self.state = "idle"
        self._last_tick = None
        if self.elapsed < 30 or self.start_wall is None:
            return None
        return FinishedWorkout(
            start=self.start_wall,
            end=self.wall_clock(),
            duration=self.elapsed,
            distance_miles=self.distance_miles,
            elevation_feet=self.elevation_feet,
            avg_bpm=round(self._bpm_total / self._bpm_count) if self._bpm_count else None,
            max_bpm=self._bpm_max or None,
            zone_seconds=list(self.zone_seconds),
            max_hr=self.max_hr,
            calories=round(self.calories, 1),
            plan_name=self.plan.plan["name"] if self.plan else None,
            samples=list(self.samples),
        )

    def discard(self) -> None:
        self.state = "idle"
        self._last_tick = None
        self._reset_totals()

    # ---- inputs ----------------------------------------------------------

    def heart_rate(self, bpm: int) -> None:
        """Called for every band reading (about once a second)."""
        now = self.clock()
        self.recent_hr.append((now, bpm))
        self._trim(self.recent_hr, now)

    def tick(self, bpm: int | None = None, have_bpm: bool = False) -> None:
        """Advance the workout. Call about once a second with the current fresh bpm."""
        now = self.clock()
        if have_bpm:
            self.bpm = bpm
        if self.state != "idle":
            self._record_speed(now)
        if self.state != "running" or self._last_tick is None:
            return
        dt = now - self._last_tick
        self._last_tick = now
        if dt <= 0 or dt > 10:   # ignore gaps (system suspended)
            return
        self.elapsed += dt
        miles = self.speed_mph * dt / 3600
        self.distance_miles += miles
        if self.plan:
            self.plan.advance(dt, miles)
        self.calories += kcal_per_min(self.speed_mph, self.incline_pct, self.bpm, self.body) * dt / 60
        if self.incline_pct > 0:
            self.elevation_feet += miles * 5280 * self.incline_pct / 100
        if self.bpm:
            self._bpm_total += self.bpm
            self._bpm_count += 1
            self._bpm_max = max(self._bpm_max, self.bpm)
            self.zone_seconds[zone_for(self.bpm, self.max_hr).number - 1] += dt
        self.samples.append(Sample(round(self.elapsed, 1), self.bpm, self.speed_mph, self.incline_pct))

    # ---- helpers ---------------------------------------------------------

    def _record_speed(self, now: float) -> None:
        self.recent_speed.append((now, self.speed_mph))
        self._trim(self.recent_speed, now)

    @staticmethod
    def _trim(buf: deque, now: float) -> None:
        cutoff = now - HISTORY_WINDOW - 5
        while buf and buf[0][0] < cutoff:
            buf.popleft()

    def pace_seconds_per_mile(self) -> float | None:
        return 3600 / self.speed_mph if self.speed_mph > 0.1 else None

    def avg_pace_seconds_per_mile(self) -> float | None:
        return self.elapsed / self.distance_miles if self.distance_miles > 0.01 else None

    def snapshot(self) -> dict:
        """Live state for the screen, with graph points as seconds-ago."""
        now = self.clock()
        return {
            "state": self.state,
            "elapsed": self.elapsed,
            "speed_mph": self.speed_mph,
            "incline_pct": self.incline_pct,
            "distance_miles": self.distance_miles,
            "elevation_feet": self.elevation_feet,
            "calories": self.calories,
            "plan": self.plan.snapshot() if self.plan else None,
            "pace_s_per_mile": self.pace_seconds_per_mile(),
            "avg_pace_s_per_mile": self.avg_pace_seconds_per_mile(),
            "zone_seconds": self.zone_seconds,
            "hr_history": [[round(now - t, 1), v] for t, v in self.recent_hr],
            "speed_history": [[round(now - t, 1), v] for t, v in self.recent_speed],
        }
