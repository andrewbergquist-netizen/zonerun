"""Calories burned, per minute.

On the moving belt: the ACSM metabolic equations for treadmill walking and running.
They're built from measured oxygen use at a known speed and grade, so with real belt
speed and incline they are the most dependable estimate (the same family treadmill
consoles use). They need weight.

With no belt speed (treadmill not connected): the Keytel et al. (2005) heart rate
equations, which need heart rate, weight, age and sex. They're only meaningful in
the exercise range, so below 90 bpm we count resting burn instead.

Both give gross calories (resting burn included), like treadmill displays and most apps.
"""
from __future__ import annotations

KCAL_PER_L_O2 = 5.0
M_PER_MIN_PER_MPH = 26.8224
WALK_RUN_MPH = 3.7          # ACSM: walking equation up to about 100 m/min
RESTING_VO2 = 3.5           # ml/kg/min, 1 MET


def acsm_kcal_per_min(mph: float, incline_pct: float, weight_kg: float) -> float:
    s = mph * M_PER_MIN_PER_MPH          # m/min
    g = max(incline_pct, 0.0) / 100      # the equations aren't defined for downhill
    if mph <= WALK_RUN_MPH:
        vo2 = 0.1 * s + 1.8 * s * g + RESTING_VO2
    else:
        vo2 = 0.2 * s + 0.9 * s * g + RESTING_VO2
    return vo2 * weight_kg / 1000 * KCAL_PER_L_O2


def keytel_kcal_per_min(bpm: float, weight_kg: float, age: int, sex: str) -> float:
    male = (-55.0969 + 0.6309 * bpm + 0.1988 * weight_kg + 0.2017 * age) / 4.184
    female = (-20.4022 + 0.4472 * bpm - 0.1263 * weight_kg + 0.074 * age) / 4.184
    v = male if sex == "male" else female if sex == "female" else (male + female) / 2
    return max(v, resting_kcal_per_min(weight_kg))


def resting_kcal_per_min(weight_kg: float) -> float:
    return RESTING_VO2 * weight_kg / 1000 * KCAL_PER_L_O2


def kcal_per_min(mph: float, incline_pct: float, bpm: int | None, body: dict) -> float:
    w = float(body.get("weight_kg") or 75)
    if mph >= 0.5:
        return acsm_kcal_per_min(mph, incline_pct, w)
    if bpm and bpm >= 90:
        return keytel_kcal_per_min(bpm, w, int(body.get("age") or 40), body.get("sex") or "")
    return resting_kcal_per_min(w)
