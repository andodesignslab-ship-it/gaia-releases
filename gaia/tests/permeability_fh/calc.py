"""
Permeability — Falling Head — calculation engine.

Pure functions. No Qt, no I/O.

Inputs structure:
    {
        "specimen": {
            "diameter_cm":           float,  # internal diameter of specimen
            "length_cm":             float,  # specimen length (L in formula)
            "standpipe_diameter_cm": float,  # standpipe internal diameter
        },
        "trials": [
            {
                "h1_cm":         float,  # initial head (cm)
                "h2_cm":         float,  # final head (cm)
                "time_s":        float,  # elapsed time (s)
                "temperature_c": float,  # water temperature for this trial (°C)
            },
            ...
        ],
        "notes": "...",
    }

Per trial:
    A    = pi/4 * diameter_cm²              (specimen area, cm²)
    a    = pi/4 * standpipe_diameter_cm²    (standpipe area, cm²)
    k_T  = (a * L) / (A * t) * ln(h1/h2)  [cm/s]
    r_T  = mu_T / mu_20                    (viscosity ratio at trial temperature)
    k_20 = k_T * r_T                       [cm/s at 20 °C reference]
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .protocol import DECIMALS_K, DECIMALS_LEN, DECIMALS_TIME


# ---------------------------------------------------------------------------
# Viscosity of water — linear interpolation (CRC Handbook, mPa·s at 1 atm)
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
    """mu_T / mu_20 — temperature-correction factor for k."""
    return round(_viscosity(temp_c) / _MU_20, 6)


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------

@dataclass
class PermFHTrial:
    trial_id:      int
    h1_cm:         float
    h2_cm:         float
    time_s:        float
    temperature_c: float
    visc_ratio:    float
    k_t:           float
    k_20:          float

    def to_dict(self) -> dict[str, Any]:
        return {
            "trial_id":      self.trial_id,
            "h1_cm":         self.h1_cm,
            "h2_cm":         self.h2_cm,
            "time_s":        self.time_s,
            "temperature_c": self.temperature_c,
            "visc_ratio":    self.visc_ratio,
            "k_t":           self.k_t,
            "k_20":          self.k_20,
        }


@dataclass
class PermFHResult:
    specimen_area_cm2:  float
    standpipe_area_cm2: float
    length_cm:          float
    trials:             list[PermFHTrial]
    mean_k_t:           float
    std_k_t:            float | None
    mean_k_20:          float
    std_k_20:           float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "specimen_area_cm2":  self.specimen_area_cm2,
            "standpipe_area_cm2": self.standpipe_area_cm2,
            "length_cm":          self.length_cm,
            "trials":             [t.to_dict() for t in self.trials],
            "mean_k_t":           self.mean_k_t,
            "std_k_t":            self.std_k_t,
            "mean_k_20":          self.mean_k_20,
            "std_k_20":           self.std_k_20,
        }


# ---------------------------------------------------------------------------
# Computation
# ---------------------------------------------------------------------------

def compute_perm_fh(inputs: dict[str, Any]) -> PermFHResult:
    """Compute k per trial and session summary. Raises ValueError on bad input."""
    spec = inputs.get("specimen") or {}
    diameter_cm           = float(spec.get("diameter_cm",           0.0))
    length_cm             = float(spec.get("length_cm",             0.0))
    standpipe_diameter_cm = float(spec.get("standpipe_diameter_cm", 0.0))

    if diameter_cm <= 0:
        raise ValueError("Specimen diameter must be greater than 0 cm.")
    if length_cm <= 0:
        raise ValueError("Specimen length must be greater than 0 cm.")
    if standpipe_diameter_cm <= 0:
        raise ValueError("Standpipe diameter must be greater than 0 cm.")

    A = round(math.pi / 4.0 * diameter_cm ** 2,           DECIMALS_LEN)
    a = round(math.pi / 4.0 * standpipe_diameter_cm ** 2, DECIMALS_LEN)

    raw_trials = inputs.get("trials") or []
    if not raw_trials:
        raise ValueError("At least one trial is required.")

    trials: list[PermFHTrial] = []
    for i, tr in enumerate(raw_trials, 1):
        h1   = float(tr.get("h1_cm",        0.0))
        h2   = float(tr.get("h2_cm",        0.0))
        time = float(tr.get("time_s",        0.0))
        temp = float(tr.get("temperature_c", 20.0))

        if h1 <= 0:
            raise ValueError(f"Trial {i}: initial head h1 must be > 0 cm.")
        if h2 <= 0:
            raise ValueError(f"Trial {i}: final head h2 must be > 0 cm.")
        if h2 >= h1:
            raise ValueError(f"Trial {i}: final head h2 must be less than initial head h1.")
        if time <= 0:
            raise ValueError(f"Trial {i}: elapsed time must be > 0 s.")
        if temp <= 0:
            raise ValueError(f"Trial {i}: water temperature must be > 0 °C.")

        r_t  = viscosity_ratio(temp)
        k_t  = round((a * length_cm) / (A * time) * math.log(h1 / h2), DECIMALS_K)
        k_20 = round(k_t * r_t, DECIMALS_K)

        trials.append(PermFHTrial(
            trial_id=i,
            h1_cm=round(h1,    DECIMALS_LEN),
            h2_cm=round(h2,    DECIMALS_LEN),
            time_s=round(time, DECIMALS_TIME),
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

    return PermFHResult(
        specimen_area_cm2=A,
        standpipe_area_cm2=a,
        length_cm=round(length_cm, DECIMALS_LEN),
        trials=trials,
        mean_k_t=mean_k_t,
        std_k_t=std_k_t,
        mean_k_20=mean_k_20,
        std_k_20=std_k_20,
    )
