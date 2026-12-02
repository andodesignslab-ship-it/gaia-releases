"""
Permeability — Constant Head — calculation engine.

Pure functions. No Qt, no I/O.

Inputs structure:
    {
        "specimen": {
            "diameter_cm":       float,  # internal diameter of mold
            "total_length_cm":   float,  # total specimen length (documentation only)
            "manometer_dist_cm": float,  # distance between manometer taps (L in Darcy's law)
            "manometer_top_cm":  float,  # top tap to top edge of specimen
            "manometer_bot_cm":  float,  # bottom tap to bottom edge of specimen
        },
        "trials": [
            {
                "volume_cm3":    float,  # effluent collected (Q, cm³ = mL)
                "head_cm":       float,  # constant hydraulic head (h, cm)
                "time_s":        float,  # collection duration (t, seconds)
                "temperature_c": float,  # water temperature for this trial (°C)
            },
            ...
        ],
        "notes": "...",
    }

Per trial:
    area_cm2 = π/4 · diameter_cm²
    k_T      = (volume_cm3 · manometer_dist_cm) / (area_cm2 · head_cm · time_s)  [cm/s]
    r_T      = μ_T / μ_20                  (viscosity ratio at trial temperature)
    k_20     = k_T × r_T                   [cm/s at 20 °C reference]

Summary:
    mean and sample std dev for both k_T and k_20
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .protocol import DECIMALS_K, DECIMALS_LEN, DECIMALS_VOL, DECIMALS_TIME


# ---------------------------------------------------------------------------
# Viscosity of water — linear interpolation from reference table
# Source: CRC Handbook values (mPa·s at 1 atm)
# ---------------------------------------------------------------------------

_VISC: dict[float, float] = {
    0.0:  1.793,  5.0:  1.519, 10.0: 1.307, 11.0: 1.274, 12.0: 1.235,
    13.0: 1.206, 14.0: 1.171, 15.0: 1.139, 16.0: 1.109, 17.0: 1.081,
    18.0: 1.053, 19.0: 1.027, 20.0: 1.002, 21.0: 0.978, 22.0: 0.955,
    23.0: 0.932, 24.0: 0.911, 25.0: 0.890, 26.0: 0.870, 27.0: 0.851,
    28.0: 0.833, 29.0: 0.815, 30.0: 0.798, 35.0: 0.723, 40.0: 0.653,
}
_VISC_TEMPS = sorted(_VISC)
_MU_20 = 1.002  # mPa·s at 20 °C


def _viscosity(temp_c: float) -> float:
    """Linear interpolation of dynamic viscosity (mPa·s) at temp_c."""
    t = float(temp_c)
    if t <= _VISC_TEMPS[0]:
        return _VISC[_VISC_TEMPS[0]]
    if t >= _VISC_TEMPS[-1]:
        return _VISC[_VISC_TEMPS[-1]]
    for i in range(len(_VISC_TEMPS) - 1):
        t0, t1 = _VISC_TEMPS[i], _VISC_TEMPS[i + 1]
        if t0 <= t <= t1:
            v0, v1 = _VISC[t0], _VISC[t1]
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return _MU_20


def viscosity_ratio(temp_c: float) -> float:
    """μ_T / μ_20 — the temperature-correction factor for k."""
    return round(_viscosity(temp_c) / _MU_20, 6)


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------

@dataclass
class PermCHTrial:
    trial_id:      int
    volume_cm3:    float
    head_cm:       float
    time_s:        float
    temperature_c: float
    visc_ratio:    float   # μ_T / μ_20 for this trial's temperature
    k_t:           float   # cm/s at test temperature
    k_20:          float   # cm/s corrected to 20 °C

    def to_dict(self) -> dict[str, Any]:
        return {
            "trial_id":      self.trial_id,
            "volume_cm3":    self.volume_cm3,
            "head_cm":       self.head_cm,
            "time_s":        self.time_s,
            "temperature_c": self.temperature_c,
            "visc_ratio":    self.visc_ratio,
            "k_t":           self.k_t,
            "k_20":          self.k_20,
        }


@dataclass
class PermCHResult:
    area_cm2:          float
    manometer_dist_cm: float
    trials:            list[PermCHTrial]
    mean_k_t:          float
    std_k_t:           float | None
    mean_k_20:         float
    std_k_20:          float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "area_cm2":          self.area_cm2,
            "manometer_dist_cm": self.manometer_dist_cm,
            "trials":            [t.to_dict() for t in self.trials],
            "mean_k_t":          self.mean_k_t,
            "std_k_t":           self.std_k_t,
            "mean_k_20":         self.mean_k_20,
            "std_k_20":          self.std_k_20,
        }


# ---------------------------------------------------------------------------
# Computation
# ---------------------------------------------------------------------------

def compute_perm_ch(inputs: dict[str, Any]) -> PermCHResult:
    """Compute k per trial and session summary.

    Raises ValueError for any validation failure.
    """
    spec = inputs.get("specimen") or {}
    diameter_cm       = float(spec.get("diameter_cm",       0.0))
    manometer_dist_cm = float(spec.get("manometer_dist_cm", 0.0))

    if diameter_cm <= 0:
        raise ValueError("Specimen diameter must be greater than 0 cm.")
    if manometer_dist_cm <= 0:
        raise ValueError("Distance between manometers must be greater than 0 cm.")

    area_cm2 = round(math.pi / 4.0 * diameter_cm ** 2, DECIMALS_LEN)

    raw_trials = inputs.get("trials") or []
    if not raw_trials:
        raise ValueError("At least one trial is required.")

    trials: list[PermCHTrial] = []
    for i, tr in enumerate(raw_trials, 1):
        vol   = float(tr.get("volume_cm3",    0.0))
        head  = float(tr.get("head_cm",       0.0))
        time  = float(tr.get("time_s",        0.0))
        temp  = float(tr.get("temperature_c", 20.0))

        if vol <= 0:
            raise ValueError(f"Trial {i}: volume collected must be > 0 cm³.")
        if head <= 0:
            raise ValueError(f"Trial {i}: hydraulic head must be > 0 cm.")
        if time <= 0:
            raise ValueError(f"Trial {i}: collection time must be > 0 s.")
        if temp <= 0:
            raise ValueError(f"Trial {i}: water temperature must be > 0 °C.")

        r_t  = viscosity_ratio(temp)
        k_t  = round((vol * manometer_dist_cm) / (area_cm2 * head * time), DECIMALS_K)
        k_20 = round(k_t * r_t, DECIMALS_K)

        trials.append(PermCHTrial(
            trial_id=i,
            volume_cm3=round(vol,  DECIMALS_VOL),
            head_cm=round(head,    DECIMALS_LEN),
            time_s=round(time,     DECIMALS_TIME),
            temperature_c=round(temp, 1),
            visc_ratio=r_t,
            k_t=k_t,
            k_20=k_20,
        ))

    k_t_vals  = [t.k_t  for t in trials]
    k_20_vals = [t.k_20 for t in trials]

    mean_k_t  = round(sum(k_t_vals)  / len(k_t_vals),  DECIMALS_K)
    mean_k_20 = round(sum(k_20_vals) / len(k_20_vals), DECIMALS_K)

    if len(trials) > 1:
        std_k_t  = round(math.sqrt(sum((v - mean_k_t)  ** 2 for v in k_t_vals)  / (len(k_t_vals)  - 1)), DECIMALS_K)
        std_k_20 = round(math.sqrt(sum((v - mean_k_20) ** 2 for v in k_20_vals) / (len(k_20_vals) - 1)), DECIMALS_K)
    else:
        std_k_t  = None
        std_k_20 = None

    return PermCHResult(
        area_cm2=area_cm2,
        manometer_dist_cm=round(manometer_dist_cm, DECIMALS_LEN),
        trials=trials,
        mean_k_t=mean_k_t,
        std_k_t=std_k_t,
        mean_k_20=mean_k_20,
        std_k_20=std_k_20,
    )
