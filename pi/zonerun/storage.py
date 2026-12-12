"""Workout history in SQLite."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .workout import FinishedWorkout, Sample

SCHEMA = """
CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    duration REAL NOT NULL,
    distance_miles REAL NOT NULL,
    elevation_feet REAL NOT NULL,
    avg_bpm INTEGER,
    max_bpm INTEGER,
    zone_seconds TEXT NOT NULL,
    max_hr INTEGER NOT NULL,
    samples TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS workouts_start ON workouts(start);
"""


class Storage:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def save(self, w: FinishedWorkout) -> int:
        cur = self.db.execute(
            "INSERT INTO workouts (start, end, duration, distance_miles, elevation_feet, avg_bpm, max_bpm,"
            " zone_seconds, max_hr, samples) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (w.start.isoformat(), w.end.isoformat(), w.duration, w.distance_miles, w.elevation_feet,
             w.avg_bpm, w.max_bpm, json.dumps(w.zone_seconds), w.max_hr,
             json.dumps([asdict(s) for s in w.samples])))
        self.db.commit()
        return int(cur.lastrowid)

    @staticmethod
    def _summary(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "start": row["start"], "end": row["end"], "duration": row["duration"],
            "distance_miles": row["distance_miles"], "elevation_feet": row["elevation_feet"],
            "avg_bpm": row["avg_bpm"], "max_bpm": row["max_bpm"],
            "zone_seconds": json.loads(row["zone_seconds"]), "max_hr": row["max_hr"],
        }

    def list(self, limit: int = 200) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, start, end, duration, distance_miles, elevation_feet, avg_bpm, max_bpm, zone_seconds, max_hr"
            " FROM workouts ORDER BY start DESC LIMIT ?", (limit,)).fetchall()
        return [self._summary(r) for r in rows]

    def get(self, workout_id: int) -> dict | None:
        row = self.db.execute("SELECT * FROM workouts WHERE id = ?", (workout_id,)).fetchone()
        if row is None:
            return None
        d = self._summary(row)
        d["samples"] = json.loads(row["samples"])
        return d

    def delete(self, workout_id: int) -> bool:
        cur = self.db.execute("DELETE FROM workouts WHERE id = ?", (workout_id,))
        self.db.commit()
        return cur.rowcount > 0

    def week_totals(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(days=7)).isoformat()
        rows = self.db.execute(
            "SELECT duration, distance_miles, zone_seconds FROM workouts WHERE start >= ?", (since,)).fetchall()
        hard = sum(json.loads(r["zone_seconds"])[3] + json.loads(r["zone_seconds"])[4] for r in rows)
        return {"count": len(rows),
                "duration": sum(r["duration"] for r in rows),
                "distance_miles": sum(r["distance_miles"] for r in rows),
                "hard_seconds": hard}


def samples_from(d: dict) -> list[Sample]:
    return [Sample(**s) for s in d.get("samples", [])]
