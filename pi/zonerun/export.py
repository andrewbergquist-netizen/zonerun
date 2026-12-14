"""Workout exports for the phone: CSV for spreadsheets, TCX for Strava, Garmin Connect,
TrainingPeaks and most fitness apps (indoor run with heart rate, speed and distance).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

METERS_PER_MILE = 1609.344


def to_csv(w: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["seconds", "heart_rate_bpm", "speed_mph", "incline_pct", "distance_miles"])
    distance = 0.0
    prev_t = 0.0
    for s in w["samples"]:
        distance += s["speed_mph"] * (s["t"] - prev_t) / 3600
        prev_t = s["t"]
        writer.writerow([s["t"], s["bpm"] if s["bpm"] is not None else "", s["speed_mph"],
                         s["incline_pct"], round(distance, 4)])
    return out.getvalue()


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt.utcoffset() in (None, timedelta(0)) else dt.isoformat()


def to_tcx(w: dict) -> str:
    start = datetime.fromisoformat(w["start"])
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"'
        ' xmlns:ns3="http://www.garmin.com/xmlschemas/ActivityExtension/v2">',
        "  <Activities>",
        '    <Activity Sport="Running">',
        f"      <Id>{_iso(start)}</Id>",
        f'      <Lap StartTime="{_iso(start)}">',
        f"        <TotalTimeSeconds>{w['duration']:.0f}</TotalTimeSeconds>",
        f"        <DistanceMeters>{w['distance_miles'] * METERS_PER_MILE:.1f}</DistanceMeters>",
        f"        <Calories>{round(w.get('calories') or 0)}</Calories>",
    ]
    if w.get("avg_bpm"):
        lines.append(f"        <AverageHeartRateBpm><Value>{w['avg_bpm']}</Value></AverageHeartRateBpm>")
    if w.get("max_bpm"):
        lines.append(f"        <MaximumHeartRateBpm><Value>{w['max_bpm']}</Value></MaximumHeartRateBpm>")
    lines += ["        <Intensity>Active</Intensity>", "        <TriggerMethod>Manual</TriggerMethod>",
              "        <Track>"]
    distance = 0.0
    prev_t = 0.0
    for s in w["samples"]:
        distance += s["speed_mph"] * (s["t"] - prev_t) / 3600
        prev_t = s["t"]
        when = start + timedelta(seconds=s["t"])
        lines.append("          <Trackpoint>")
        lines.append(f"            <Time>{_iso(when)}</Time>")
        lines.append(f"            <DistanceMeters>{distance * METERS_PER_MILE:.1f}</DistanceMeters>")
        if s["bpm"]:
            lines.append(f"            <HeartRateBpm><Value>{s['bpm']}</Value></HeartRateBpm>")
        lines.append("            <Extensions><ns3:TPX>"
                     f"<ns3:Speed>{s['speed_mph'] * METERS_PER_MILE / 3600:.3f}</ns3:Speed>"
                     "</ns3:TPX></Extensions>")
        lines.append("          </Trackpoint>")
    lines += ["        </Track>", "      </Lap>",
              f"      <Notes>{escape('Treadmill run recorded with ZoneRun')}</Notes>",
              "    </Activity>", "  </Activities>", "</TrainingCenterDatabase>", ""]
    return "\n".join(lines)
