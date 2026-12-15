"""Planned workouts: blocks of steps (time, distance or "until ready"), with repeats and time caps.

A plan looks like:

    {"name": "Endurance x3",
     "blocks": [
        {"name": "Block 1", "cap_s": 720, "repeat": 4, "goal": "Go as far as you can",
         "steps": [{"effort": "push", "measure": "time", "value": 120, "note": "Power walk 5%+"},
                   {"effort": "base", "measure": "time", "value": 60}],
         "after": [{"effort": "walk", "measure": "time", "value": 90}]}]}

`steps` run `repeat` times (0 means "keep repeating until the time cap"). The cap, counted from
the start of the block, ends the repeats early. `after` steps then run without a cap.
Step measures: "time" (value in seconds), "distance" (value in meters), "ready" (until Next).
"""
from __future__ import annotations

import copy

EFFORTS = {
    "base": "Base",
    "push": "Push",
    "all_out": "All out",
    "walk": "Walk recovery",
    "distance": "Tread for distance",
    "base_push": "Base to push",
    "push_all_out": "Push to all out",
    "custom": "Custom",
}
MEASURES = ("time", "distance", "ready")
M_PER_MI = 1609.344


def _num(v, lo, hi, default=0.0) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def clean_step(s: dict) -> dict:
    effort = s.get("effort") if s.get("effort") in EFFORTS else "base"
    measure = s.get("measure") if s.get("measure") in MEASURES else "time"
    value = 0.0 if measure == "ready" else _num(s.get("value"), 1, 6 * 3600 if measure == "time" else 50000, 60)
    out = {"effort": effort, "measure": measure, "value": round(value, 1),
           "note": str(s.get("note") or "")[:100]}
    label = str(s.get("label") or "")[:30]
    if label:
        out["label"] = label
    return out


def clean_plan(p: dict) -> dict:
    """Validate a plan from the editor or the API."""
    blocks = []
    for i, b in enumerate((p.get("blocks") or [])[:12]):
        steps = [clean_step(s) for s in (b.get("steps") or [])[:20]]
        after = [clean_step(s) for s in (b.get("after") or [])[:10]]
        if not steps and not after:
            continue
        repeat = int(_num(b.get("repeat", 1), 0, 50, 1))
        cap = int(_num(b.get("cap_s", 0), 0, 4 * 3600, 0))
        if repeat == 0 and not cap:
            repeat = 1          # "until time is called" needs a time
        blocks.append({"name": str(b.get("name") or f"Block {i + 1}")[:30], "cap_s": cap, "repeat": repeat,
                       "goal": str(b.get("goal") or "")[:120], "steps": steps, "after": after})
    if not blocks:
        raise ValueError("a workout needs at least one step")
    return {"name": " ".join(str(p.get("name") or "Workout").split())[:40] or "Workout", "blocks": blocks}


def step_label(s: dict) -> str:
    return s.get("label") or EFFORTS.get(s["effort"], "Step")


def layout(plan: dict) -> list[dict]:
    """Every block with its steps, for drawing the whole workout like a printed card."""
    def steps(lst):
        return [{**s, "label": step_label(s)} for s in lst]
    return [{"name": b["name"], "goal": b["goal"], "cap_s": b["cap_s"], "repeat": b["repeat"],
             "steps": steps(b["steps"]), "after": steps(b["after"])} for b in plan["blocks"]]


def planned_seconds(plan: dict) -> float | None:
    """Rough length, for the list. None if it depends on distance or "until ready"."""
    total = 0.0
    for b in plan["blocks"]:
        if b["repeat"] == 0:
            main = b["cap_s"]
        else:
            if any(s["measure"] != "time" for s in b["steps"]):
                return None
            main = sum(s["value"] for s in b["steps"]) * b["repeat"]
            if b["cap_s"]:
                main = min(main, b["cap_s"])
        if any(s["measure"] != "time" for s in b["after"]):
            return None
        total += main + sum(s["value"] for s in b["after"])
    return total


class PlanRunner:
    """Where we are in a plan. Fed active time and distance by the workout engine."""

    def __init__(self, plan: dict, plan_id: int | None = None) -> None:
        self.plan = copy.deepcopy(plan)
        self.plan_id = plan_id
        self.block = 0
        self.phase = "steps"      # steps | after | done
        self.round = 1            # repeat number within the block
        self.step = 0
        self.block_elapsed = 0.0
        self.step_elapsed = 0.0
        self.step_m = 0.0
        self.block_m = 0.0
        self.block_distances: list[float] = []
        self.changes = 0          # goes up on every step change, so screens can beep
        self._layout = layout(self.plan)
        self._skip_empty()

    # ---- moving through the plan -------------------------------------------

    @property
    def done(self) -> bool:
        return self.phase == "done"

    def _blk(self) -> dict:
        return self.plan["blocks"][self.block]

    def _list(self) -> list[dict]:
        return self._blk()["steps"] if self.phase == "steps" else self._blk()["after"]

    def current(self) -> dict | None:
        if self.done:
            return None
        lst = self._list()
        return lst[self.step] if self.step < len(lst) else None

    def _new_step(self) -> None:
        self.step_elapsed = 0.0
        self.step_m = 0.0
        self.changes += 1

    def _skip_empty(self) -> None:
        while not self.done and not self._list():
            if self.phase == "steps":
                self.phase = "after"
            else:
                self._next_block()

    def _next_block(self) -> None:
        self.block_distances.append(self.block_m)
        self.block += 1
        self.block_elapsed = 0.0
        self.block_m = 0.0
        self.round = 1
        self.step = 0
        if self.block >= len(self.plan["blocks"]):
            self.phase = "done"
            self.block = len(self.plan["blocks"]) - 1
        else:
            self.phase = "steps"

    def _capped(self) -> bool:
        cap = self._blk()["cap_s"]
        return self.phase == "steps" and cap > 0 and self.block_elapsed >= cap

    def _to_after(self) -> None:
        self.phase = "after"
        self.step = 0
        self._skip_empty()

    def next(self) -> None:
        """Move on: the step's target was reached, or the runner tapped Next."""
        if self.done:
            return
        b = self._blk()
        self.step += 1
        if self.phase == "steps" and self.step >= len(b["steps"]):
            more = b["repeat"] == 0 or self.round < b["repeat"]
            if more and not self._capped():
                self.round += 1
                self.step = 0
            else:
                self._to_after()
        elif self.phase == "after" and self.step >= len(b["after"]):
            self._next_block()
            self._skip_empty()
        self._new_step()

    def back(self) -> None:
        """Restart the current step, or go to the previous one if it just started."""
        if self.done:
            return
        if self.step_elapsed > 3 or self.step == 0:
            self.step_elapsed = 0.0
            self.step_m = 0.0
        else:
            self.step -= 1
            self._new_step()

    def advance(self, dt: float, miles: float) -> None:
        if self.done:
            return
        m = miles * M_PER_MI
        self.block_elapsed += dt
        self.step_elapsed += dt
        self.step_m += m
        self.block_m += m
        if self._capped():
            self._to_after()
            self._new_step()
            return
        s = self.current()
        if s is None:
            return
        if (s["measure"] == "time" and self.step_elapsed >= s["value"]) or \
           (s["measure"] == "distance" and self.step_m >= s["value"] - 0.5):
            self.next()

    # ---- for the screen -----------------------------------------------------

    def _first_from(self, block: int) -> dict | None:
        """First step of a block (or of a later one, skipping empty blocks)."""
        for b in self.plan["blocks"][block:]:
            if b["steps"] or b["after"]:
                return (b["steps"] or b["after"])[0]
        return None

    def _peek(self, cap_first: bool = False) -> dict | None:
        """The step after this one. None means the workout ends. With cap_first, assume the
        block's time cap runs out before the current step finishes."""
        if self.done:
            return None
        b = self._blk()
        if self.phase == "steps" and not cap_first:
            if self.step + 1 < len(b["steps"]):
                return b["steps"][self.step + 1]
            if b["repeat"] == 0 or self.round < b["repeat"]:
                return b["steps"][0]
        if self.phase == "steps" and b["after"]:
            return b["after"][0]
        if self.phase == "after" and self.step + 1 < len(b["after"]):
            return b["after"][self.step + 1]
        return self._first_from(self.block + 1)

    def next_part(self) -> dict | None:
        """What comes next and how far away it is, for the countdown under the clock.
        Time steps count down in seconds, distance steps in meters, ready steps wait for Next."""
        cur = self.current()
        if cur is None:
            return None
        b = self._blk()
        cap_left = max(b["cap_s"] - self.block_elapsed, 0) if b["cap_s"] and self.phase == "steps" else None
        out = {"measure": cur["measure"], "in_s": None, "in_m": None, "cap_left_s": cap_left}
        cap_first = False
        if cur["measure"] == "time":
            out["in_s"] = max(cur["value"] - self.step_elapsed, 0)
            if cap_left is not None and cap_left < out["in_s"]:
                out["in_s"], cap_first = cap_left, True
        elif cur["measure"] == "distance":
            out["in_m"] = max(cur["value"] - self.step_m, 0)
        nxt = self._peek(cap_first)
        out["label"] = step_label(nxt) if nxt else "Finish"
        out["effort"] = nxt["effort"] if nxt else None
        return out

    def _progress(self, s: dict) -> float:
        if s["measure"] == "time":
            return min(self.step_elapsed / s["value"], 1.0)
        if s["measure"] == "distance":
            return min(self.step_m / s["value"], 1.0)
        return 0.0

    def snapshot(self) -> dict:
        b = self._blk()
        cards = []
        for phase in ("steps", "after"):
            for i, s in enumerate(b[phase]):
                if self.done or (phase == "steps" and self.phase == "after"):
                    state, prog = "done", 1.0
                elif phase == self.phase and i == self.step:
                    state, prog = "now", self._progress(s)
                elif (phase == self.phase and i < self.step):
                    state, prog = "done", 1.0
                else:
                    state, prog = "next", 0.0
                cards.append({**s, "label": step_label(s), "phase": phase, "state": state,
                              "progress": round(prog, 3)})
        cur = self.current()
        left = None
        if cur and cur["measure"] == "time":
            left = max(cur["value"] - self.step_elapsed, 0)
        cap_left = max(b["cap_s"] - self.block_elapsed, 0) if b["cap_s"] and self.phase == "steps" else None
        return {
            "id": self.plan_id,
            "name": self.plan["name"],
            "done": self.done,
            "block": self.block,
            "blocks": [{"name": x["name"], "goal": x["goal"]} for x in self.plan["blocks"]],
            "block_name": b["name"],
            "goal": b["goal"],
            "round": self.round,
            "repeat": b["repeat"],
            "phase": self.phase,
            "cards": cards,
            "step_left_s": left,
            "step_left_m": max(cur["value"] - self.step_m, 0) if cur and cur["measure"] == "distance" else None,
            "cap_left_s": cap_left,
            "block_elapsed": self.block_elapsed,
            "block_m": self.block_m,
            "block_distances": self.block_distances,
            "changes": self.changes,
            "next_part": self.next_part(),
            "layout": self._layout,
        }


def _t(effort, seconds, note=""):
    return {"effort": effort, "measure": "time", "value": seconds, "note": note}


def _d(effort, miles, note=""):
    return {"effort": effort, "measure": "distance", "value": round(miles * M_PER_MI, 1), "note": note}


READY_WALK = {"effort": "walk", "measure": "ready", "value": 0, "note": "Until you're ready"}

# The templates AB shared, as starting points. Edit or delete them in the Workouts tab.
STARTERS = [
    {"name": "Endurance x3", "blocks": [
        {"name": "Block 1", "cap_s": 720, "repeat": 4, "goal": "Go as far as you can",
         "steps": [_t("push", 120, "Power walk 5%+"), _t("base", 60)], "after": [_t("walk", 90)]},
        {"name": "Block 2", "cap_s": 720, "repeat": 3, "goal": "Match or beat block 1",
         "steps": [_t("push", 180, "Power walk 4%+"), _t("base", 60)], "after": [_t("walk", 90)]},
        {"name": "Block 3", "cap_s": 720, "repeat": 2, "goal": "Your pace. Match or beat block 2",
         "steps": [_t("distance", 300), _t("base", 60)], "after": [_t("all_out", 60, "Power walk 10%+")]},
    ]},
    {"name": "Builds and all outs", "blocks": [
        {"name": "Builds 1", "cap_s": 690, "repeat": 0, "goal": "Repeat until time is called",
         "steps": [_d("base", 0.2), _d("base_push", 0.2, "Power walk 0.1 mi at 1-5%"),
                   _d("push", 0.2, "Power walk 0.1 mi at 5%+"), READY_WALK],
         "after": [_t("walk", 90)]},
        {"name": "All outs 1", "cap_s": 300, "repeat": 0, "goal": "Repeat until time is called",
         "steps": [_d("all_out", 0.1, "Power walk 0.05 mi at 10%+"), READY_WALK], "after": [_t("walk", 90)]},
        {"name": "Builds 2", "cap_s": 690, "repeat": 0, "goal": "Repeat until time is called",
         "steps": [_d("base", 0.2), _d("base_push", 0.2, "Power walk 0.1 mi at 1-5%"),
                   _d("push", 0.2, "Power walk 0.1 mi at 5%+"), READY_WALK],
         "after": [_t("walk", 90)]},
        {"name": "All outs 2", "cap_s": 300, "repeat": 0, "goal": "Repeat until time is called",
         "steps": [_d("all_out", 0.1, "Power walk 0.05 mi at 10%+"), READY_WALK], "after": []},
    ]},
    {"name": "Push and base ladder", "blocks": [
        {"name": "Block 1", "cap_s": 930, "repeat": 0, "goal": "Go as far as you can",
         "steps": [_d("push", 0.4), _d("base", 0.2)], "after": [_t("walk", 90)]},
        {"name": "Block 2", "cap_s": 930, "repeat": 0, "goal": "Match or beat block 1",
         "steps": [_d("push", 0.4), _d("base", 0.2)], "after": [_t("walk", 90)]},
        {"name": "Finisher", "cap_s": 0, "repeat": 1, "goal": "Build every minute",
         "steps": [_t("base", 60), _t("base_push", 60), _t("push", 60), _t("push_all_out", 60), _t("all_out", 60)],
         "after": []},
    ]},
    {"name": "One long block", "blocks": [
        {"name": "Long block", "cap_s": 0, "repeat": 4, "goal": "Your pace, as far as you can",
         "steps": [_t("distance", 360), _t("walk", 90)],
         "after": [_t("distance", 360), _t("all_out", 60)]},
    ]},
]
