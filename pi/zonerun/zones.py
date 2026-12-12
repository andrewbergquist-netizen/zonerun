"""Five heart rate zones as a percent of max heart rate."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Zone:
    number: int
    name: str
    lower_fraction: float
    color: str  # CSS color


ZONES: tuple[Zone, ...] = (
    Zone(1, "Recovery", 0.00, "#8c99ad"),
    Zone(2, "Easy", 0.61, "#338ce6"),
    Zone(3, "Steady", 0.71, "#2eb373"),
    Zone(4, "Hard", 0.84, "#f2b326"),
    Zone(5, "Max", 0.92, "#e0404d"),
)


def estimated_max_hr(age: int) -> int:
    """Tanaka estimate: 208 - 0.7 x age."""
    return round(208 - 0.7 * age)


def zone_for(bpm: int, max_hr: int) -> Zone:
    if max_hr <= 0:
        return ZONES[0]
    fraction = bpm / max_hr
    current = ZONES[0]
    for z in ZONES:
        if fraction >= z.lower_fraction:
            current = z
    return current


def lower_bpm(zone: Zone, max_hr: int) -> int:
    return round(zone.lower_fraction * max_hr)


def zone_table(max_hr: int) -> list[dict]:
    """Zones with their bpm ranges, for the UI."""
    rows = []
    for i, z in enumerate(ZONES):
        low = lower_bpm(z, max_hr)
        high = lower_bpm(ZONES[i + 1], max_hr) - 1 if i + 1 < len(ZONES) else None
        rows.append({"number": z.number, "name": z.name, "color": z.color,
                     "low": low, "high": high, "lower_fraction": z.lower_fraction})
    return rows
