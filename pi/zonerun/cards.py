"""The workout card library: data/cards.txt turned into plans.

The text format, one line each:

    # 12                                  starts card 12 (the workout is called "Card 12")
    B Block 1 | 12:00 | until | Goal      block: name | time cap (m:ss, 0 for none) | rounds or "until" | goal
    S push d0.25 | PW 0.13 mi @ 6%+       a step: effort, then t1:30 (time), d0.25 (miles), k0.16 (km)
    A walk t1:30                          or r (until ready); "A" lines run once after the rounds
    S custom[Speed surge] t0:30           a custom effort with its own label
    C Block 3 | 1 | Goal                  copy of block 1 of this card, with a new name and goal
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from .plans import EFFORTS, M_PER_MI, clean_plan

CARDS_FILE = Path(__file__).with_name("data") / "cards.txt"


def _clock(s: str) -> int:
    s = s.strip()
    if s in ("", "0"):
        return 0
    m, _, sec = s.partition(":")
    return int(m) * 60 + int(sec or 0)


def _step(spec: str) -> dict:
    head, _, note = spec.partition("|")
    m = re.fullmatch(r"\s*(custom\[([^\]]+)\]|[a-z_]+)\s+([tdkr])([\d.:]*)\s*", head)
    if not m:
        raise ValueError(f"bad step: {spec!r}")
    effort, label, kind, val = m.group(1), m.group(2), m.group(3), m.group(4)
    if label:
        effort = "custom"
    if effort not in EFFORTS:
        raise ValueError(f"unknown effort: {effort!r}")
    if kind == "t":
        step = {"measure": "time", "value": _clock(val)}
    elif kind == "d":
        step = {"measure": "distance", "value": round(float(val) * M_PER_MI, 1)}
    elif kind == "k":
        step = {"measure": "distance", "value": round(float(val) * 1000, 1)}
    else:
        step = {"measure": "ready", "value": 0}
    step = {"effort": effort, **step, "note": note.strip()}
    if label:
        step["label"] = label
    return step


def parse_cards(text: str) -> list[dict]:
    plans: list[dict] = []
    cur: dict | None = None
    blk: dict | None = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        kind, _, rest = line.partition(" ")
        try:
            if kind == "#":
                cur = {"name": f"Card {rest.strip()}", "blocks": []}
                plans.append(cur)
                blk = None
            elif kind == "B":
                name, cap, rounds, goal = (x.strip() for x in rest.split("|", 3))
                blk = {"name": name, "cap_s": _clock(cap), "repeat": 0 if rounds == "until" else int(rounds),
                       "goal": goal, "steps": [], "after": []}
                cur["blocks"].append(blk)
            elif kind == "C":
                name, src, goal = (x.strip() for x in rest.split("|", 2))
                blk = copy.deepcopy(cur["blocks"][int(src) - 1])
                blk.update(name=name, goal=goal)
                cur["blocks"].append(blk)
            elif kind in ("S", "A"):
                blk["steps" if kind == "S" else "after"].append(_step(rest))
            else:
                raise ValueError(f"unknown line type {kind!r}")
        except (ValueError, TypeError, IndexError, AttributeError) as e:
            raise ValueError(f"cards.txt line {n}: {e}") from e
    return [clean_plan(p) for p in plans]


def load_cards() -> list[dict]:
    return parse_cards(CARDS_FILE.read_text())
