"""User settings, stored as JSON in the data folder."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .zones import estimated_max_hr


@dataclass
class Settings:
    age: int = 40
    max_hr_override: int = 0          # 0 = use the age estimate
    metric: bool = False
    band_address: str | None = None   # last connected band, reconnects automatically
    band_name: str | None = None
    speed_presets: list[float] = field(default_factory=lambda: [3, 4, 5, 6, 7, 8, 9, 10])
    incline_presets: list[float] = field(default_factory=lambda: [0, 1, 2, 4, 6, 8, 10, 12])

    @property
    def max_hr(self) -> int:
        return self.max_hr_override if self.max_hr_override > 0 else estimated_max_hr(self.age)

    def public(self) -> dict:
        d = asdict(self)
        d["max_hr"] = self.max_hr
        d["estimated_max_hr"] = estimated_max_hr(self.age)
        return d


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
        if "age" in changes:
            s.age = max(10, min(100, int(changes["age"])))
        if "max_hr_override" in changes:
            v = int(changes["max_hr_override"])
            s.max_hr_override = 0 if v <= 0 else max(100, min(230, v))
        if "metric" in changes:
            s.metric = bool(changes["metric"])
        if "speed_presets" in changes:
            s.speed_presets = [float(x) for x in changes["speed_presets"]][:8]
        if "incline_presets" in changes:
            s.incline_presets = [float(x) for x in changes["incline_presets"]][:8]
        self.save()
        return s
