"""User settings, stored as JSON in the data folder."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path



@dataclass
class Settings:
    """Settings shared by everyone. Per-person settings (age, max HR, band) live in profiles."""
    metric: bool = False
    active_profile_id: int | None = None
    # Single-user fields from before profiles existed; moved into the first profile on upgrade.
    age: int = 40
    max_hr_override: int = 0
    band_address: str | None = None
    band_name: str | None = None
    speed_presets: list[float] = field(default_factory=lambda: [3, 4, 5, 6, 7, 8, 9, 10])
    incline_presets: list[float] = field(default_factory=lambda: [0, 1, 2, 4, 6, 8, 10, 12])

    def public(self) -> dict:
        return {"metric": self.metric, "active_profile_id": self.active_profile_id,
                "speed_presets": self.speed_presets, "incline_presets": self.incline_presets}


class SettingsStore:
    def __init__(self, path: Path):
        self.path = path
        self.settings = self._load()

    def _load(self) -> Settings:
        try:
            raw = json.loads(self.path.read_text())
            known = {k: v for k, v in raw.items() if k in Settings.__dataclass_fields__}
            return Settings(**known)
        except (FileNotFoundError, json.JSONDecodeError, TypeError):
            return Settings()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self.settings), indent=2))
        tmp.replace(self.path)

    def update(self, changes: dict) -> Settings:
        s = self.settings
        if "metric" in changes:
            s.metric = bool(changes["metric"])
        if "speed_presets" in changes:
            s.speed_presets = [float(x) for x in changes["speed_presets"]][:8]
        if "incline_presets" in changes:
            s.incline_presets = [float(x) for x in changes["incline_presets"]][:8]
        self.save()
        return s
