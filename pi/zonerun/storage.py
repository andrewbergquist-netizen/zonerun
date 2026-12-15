"""Workout history in SQLite."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .workout import FinishedWorkout, Sample
from .zones import estimated_max_hr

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
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    body TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    age INTEGER NOT NULL DEFAULT 40,
    max_hr_override INTEGER NOT NULL DEFAULT 0,
    band_address TEXT,
    band_name TEXT,
    weight_kg REAL NOT NULL DEFAULT 75,
    sex TEXT NOT NULL DEFAULT ''
);
"""

PROFILE_FIELDS = ("name", "age", "max_hr_override", "band_address", "band_name", "weight_kg", "sex")


class Storage:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(workouts)")}
        if "profile_id" not in cols:   # history from before profiles existed
            self.db.execute("ALTER TABLE workouts ADD COLUMN profile_id INTEGER")
        if "calories" not in cols:
            self.db.execute("ALTER TABLE workouts ADD COLUMN calories REAL")
        if "plan_name" not in cols:
            self.db.execute("ALTER TABLE workouts ADD COLUMN plan_name TEXT")
        pcols = {r["name"] for r in self.db.execute("PRAGMA table_info(profiles)")}
        if "weight_kg" not in pcols:
            self.db.execute("ALTER TABLE profiles ADD COLUMN weight_kg REAL NOT NULL DEFAULT 75")
        if "sex" not in pcols:
            self.db.execute("ALTER TABLE profiles ADD COLUMN sex TEXT NOT NULL DEFAULT ''")
        self.db.commit()

    def save(self, w: FinishedWorkout, profile_id: int | None = None) -> int:
        cur = self.db.execute(
            "INSERT INTO workouts (start, end, duration, distance_miles, elevation_feet, avg_bpm, max_bpm,"
            " zone_seconds, max_hr, samples, profile_id, calories, plan_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (w.start.isoformat(), w.end.isoformat(), w.duration, w.distance_miles, w.elevation_feet,
             w.avg_bpm, w.max_bpm, json.dumps(w.zone_seconds), w.max_hr,
             json.dumps([asdict(s) for s in w.samples]), profile_id, w.calories, w.plan_name))
        self.db.commit()
        return int(cur.lastrowid)

    @staticmethod
    def _summary(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "start": row["start"], "end": row["end"], "duration": row["duration"],
            "distance_miles": row["distance_miles"], "elevation_feet": row["elevation_feet"],
            "avg_bpm": row["avg_bpm"], "max_bpm": row["max_bpm"],
            "zone_seconds": json.loads(row["zone_seconds"]), "max_hr": row["max_hr"],
            "profile_id": row["profile_id"], "calories": row["calories"],
            "plan_name": row["plan_name"],
        }

    def list(self, limit: int = 200, profile_id: int | None = None) -> list[dict]:
        where, args = ("WHERE profile_id = ?", [profile_id]) if profile_id else ("", [])
        rows = self.db.execute(
            "SELECT id, start, end, duration, distance_miles, elevation_feet, avg_bpm, max_bpm, zone_seconds, max_hr,"
            f" profile_id, calories, plan_name FROM workouts {where} ORDER BY start DESC LIMIT ?", (*args, limit)).fetchall()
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

    def week_totals(self, now: datetime | None = None, profile_id: int | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(days=7)).isoformat()
        sql = "SELECT duration, distance_miles, zone_seconds, calories FROM workouts WHERE start >= ?"
        args: list = [since]
        if profile_id:
            sql += " AND profile_id = ?"
            args.append(profile_id)
        rows = self.db.execute(sql, args).fetchall()
        hard = sum(json.loads(r["zone_seconds"])[3] + json.loads(r["zone_seconds"])[4] for r in rows)
        return {"count": len(rows),
                "duration": sum(r["duration"] for r in rows),
                "distance_miles": sum(r["distance_miles"] for r in rows),
                "hard_seconds": hard,
                "calories": round(sum(r["calories"] or 0 for r in rows))}


    # ---- planned workouts -------------------------------------------------------

    def seed_plans(self, starters: list[dict], key: str = "plans_seeded") -> None:
        """Add a set of workouts once (not again if someone deletes them). `key` names the set."""
        if self.db.execute("SELECT 1 FROM meta WHERE key = ?", (key,)).fetchone():
            return
        for p in starters:
            self.add_plan(p)
        self.db.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (key,))
        self.db.commit()

    @staticmethod
    def _plan(row: sqlite3.Row) -> dict:
        return {"id": row["id"], **json.loads(row["body"]), "updated": row["updated"]}

    def plans(self) -> list[dict]:
        rows = [self._plan(r) for r in self.db.execute("SELECT * FROM plans")]
        # Natural order, so "Card 9" comes before "Card 10"
        return sorted(rows, key=lambda p: [int(t) if t.isdigit() else t.lower()
                                           for t in re.split(r"(\d+)", p["name"])])

    def plan(self, plan_id: int) -> dict | None:
        row = self.db.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        return self._plan(row) if row else None

    def add_plan(self, plan: dict) -> dict:
        cur = self.db.execute("INSERT INTO plans (name, body, updated) VALUES (?,?,?)",
                              (plan["name"], json.dumps(plan), datetime.now(timezone.utc).isoformat()))
        self.db.commit()
        return self.plan(int(cur.lastrowid))

    def update_plan(self, plan_id: int, plan: dict) -> dict | None:
        cur = self.db.execute("UPDATE plans SET name = ?, body = ?, updated = ? WHERE id = ?",
                              (plan["name"], json.dumps(plan), datetime.now(timezone.utc).isoformat(), plan_id))
        self.db.commit()
        return self.plan(plan_id) if cur.rowcount else None

    def delete_plan(self, plan_id: int) -> bool:
        cur = self.db.execute("DELETE FROM plans WHERE id = ?", (plan_id,))
        self.db.commit()
        return cur.rowcount > 0

    # ---- people -------------------------------------------------------------

    @staticmethod
    def _profile(row: sqlite3.Row) -> dict:
        d = {k: row[k] for k in ("id", *PROFILE_FIELDS)}
        d["estimated_max_hr"] = estimated_max_hr(d["age"])
        d["max_hr"] = d["max_hr_override"] if d["max_hr_override"] > 0 else d["estimated_max_hr"]
        return d

    def profiles(self) -> list[dict]:
        return [self._profile(r) for r in self.db.execute("SELECT * FROM profiles ORDER BY name COLLATE NOCASE")]

    def profile(self, profile_id: int | None) -> dict | None:
        if not profile_id:
            return None
        row = self.db.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        return self._profile(row) if row else None

    def profile_for_band(self, address: str) -> dict | None:
        row = self.db.execute("SELECT * FROM profiles WHERE band_address = ?", (address,)).fetchone()
        return self._profile(row) if row else None

    def add_profile(self, name: str, age: int = 40, max_hr_override: int = 0,
                    band_address: str | None = None, band_name: str | None = None) -> dict:
        cur = self.db.execute(
            "INSERT INTO profiles (name, age, max_hr_override, band_address, band_name) VALUES (?,?,?,?,?)",
            (clean_name(name), clamp_age(age), clamp_max(max_hr_override), band_address, band_name))
        self.db.commit()
        return self.profile(int(cur.lastrowid))

    def update_profile(self, profile_id: int, changes: dict) -> dict | None:
        p = self.profile(profile_id)
        if p is None:
            return None
        if "name" in changes:
            p["name"] = clean_name(changes["name"])
        if "age" in changes:
            p["age"] = clamp_age(changes["age"])
        if "max_hr_override" in changes:
            p["max_hr_override"] = clamp_max(changes["max_hr_override"])
        if "weight_kg" in changes:
            p["weight_kg"] = clamp_weight(changes["weight_kg"])
        if "sex" in changes:
            p["sex"] = changes["sex"] if changes["sex"] in ("male", "female") else ""
        for k in ("band_address", "band_name"):
            if k in changes:
                p[k] = changes[k] or None
        if p["band_address"]:   # a band belongs to one person
            self.db.execute("UPDATE profiles SET band_address = NULL, band_name = NULL"
                            " WHERE band_address = ? AND id != ?", (p["band_address"], profile_id))
        self.db.execute("UPDATE profiles SET name=?, age=?, max_hr_override=?, band_address=?, band_name=?,"
                        " weight_kg=?, sex=?"
                        " WHERE id=?", (*(p[k] for k in PROFILE_FIELDS), profile_id))
        self.db.commit()
        return self.profile(profile_id)

    def delete_profile(self, profile_id: int) -> bool:
        """Removes the person; their workouts stay in history without a name."""
        cur = self.db.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
        self.db.execute("UPDATE workouts SET profile_id = NULL WHERE profile_id = ?", (profile_id,))
        self.db.commit()
        return cur.rowcount > 0

    def known_bands(self) -> dict[str, str | None]:
        rows = self.db.execute("SELECT band_address, band_name FROM profiles WHERE band_address IS NOT NULL")
        return {r["band_address"]: r["band_name"] for r in rows}


def clean_name(name) -> str:
    name = " ".join(str(name or "").split())[:40]
    return name or "Runner"


def clamp_age(age) -> int:
    return max(10, min(100, int(age)))


def clamp_weight(v) -> float:
    return round(max(30.0, min(250.0, float(v))), 1)


def clamp_max(v) -> int:
    v = int(v or 0)
    return 0 if v <= 0 else max(100, min(230, v))


def samples_from(d: dict) -> list[Sample]:
    return [Sample(**s) for s in d.get("samples", [])]
