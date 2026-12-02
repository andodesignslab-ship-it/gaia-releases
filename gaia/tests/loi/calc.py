"""
Loss on Ignition — calculation engine.

Pure functions. No Qt, no I/O.

Inputs structure:
    {
        "replicates": [
            {
                "crucible_id": str,
                "tare_g":   float,   # empty crucible mass
                "before_g": float,   # crucible + oven-dry soil BEFORE ignition
                "after_g":  float,   # crucible + ash AFTER ignition
                "temp_c":   float,   # ignition temperature (°C)
            },
            ...
        ],
        "notes": "...",
    }

Per replicate:
    soil_dry_g  = before_g - tare_g
    ash_g       = after_g  - tare_g
    mass_lost_g = before_g - after_g
    loi_pct     = mass_lost_g / soil_dry_g * 100

Summary:
    mean_loi_pct  = arithmetic mean of loi_pct across replicates
    std_loi_pct   = sample std dev (None when only 1 replicate)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .protocol import DECIMALS_MASS, DECIMALS_PCT


# -----------------------------------------------------------------------------
# Result containers
# -----------------------------------------------------------------------------

@dataclass
class LOIReplicate:
    """Per-replicate LOI outputs."""
    rep_id:       int
    crucible_id:  str
    tare_g:       float
    before_g:     float
    after_g:      float
    temp_c:       float
    soil_dry_g:   float
    ash_g:        float
    mass_lost_g:  float
    loi_pct:      float

    def to_dict(self) -> dict[str, Any]:
        return {
            "rep_id":      self.rep_id,
            "crucible_id": self.crucible_id,
            "tare_g":      self.tare_g,
            "before_g":    self.before_g,
            "after_g":     self.after_g,
            "temp_c":      self.temp_c,
            "soil_dry_g":  self.soil_dry_g,
            "ash_g":       self.ash_g,
            "mass_lost_g": self.mass_lost_g,
            "loi_pct":     self.loi_pct,
        }


@dataclass
class LOIResult:
    """Session-level LOI summary."""
    replicates:   list[LOIReplicate]
    mean_loi_pct: float
    std_loi_pct:  float | None   # None when only 1 replicate

    def to_dict(self) -> dict[str, Any]:
        return {
            "replicates":   [r.to_dict() for r in self.replicates],
            "mean_loi_pct": self.mean_loi_pct,
            "std_loi_pct":  self.std_loi_pct,
        }


# -----------------------------------------------------------------------------
# Computation
# -----------------------------------------------------------------------------

def compute_loi(inputs: dict[str, Any]) -> LOIResult:
    """Compute LOI per replicate and session summary.

    Raises ValueError for any validation failure so callers can show a
    user-facing message without catching unexpected exceptions.
    """
    raw_reps = inputs.get("replicates") or []
    if not raw_reps:
        raise ValueError("At least one replicate is required.")

    reps: list[LOIReplicate] = []
    for i, r in enumerate(raw_reps, 1):
        crucible_id = str(r.get("crucible_id", "")).strip()
        tare_g   = float(r["tare_g"])
        before_g = float(r["before_g"])
        after_g  = float(r["after_g"])
        temp_c   = float(r["temp_c"])

        if before_g <= tare_g:
            raise ValueError(
                f"Replicate {i}: before_g ({before_g:.2f} g) must be "
                f"greater than tare_g ({tare_g:.2f} g)."
            )
        if after_g < tare_g:
            raise ValueError(
                f"Replicate {i}: after_g ({after_g:.2f} g) cannot be "
                f"less than tare_g ({tare_g:.2f} g)."
            )
        if after_g > before_g:
            raise ValueError(
                f"Replicate {i}: after_g ({after_g:.2f} g) cannot exceed "
                f"before_g ({before_g:.2f} g) — mass cannot increase on ignition."
            )
        if temp_c <= 0:
            raise ValueError(f"Replicate {i}: ignition temperature must be > 0 °C.")

        soil_dry_g  = round(before_g - tare_g, DECIMALS_MASS)
        ash_g_val   = round(after_g  - tare_g, DECIMALS_MASS)
        mass_lost_g = round(before_g - after_g, DECIMALS_MASS)
        loi_pct     = round(mass_lost_g / soil_dry_g * 100, DECIMALS_PCT)

        reps.append(LOIReplicate(
            rep_id=i,
            crucible_id=crucible_id,
            tare_g=round(tare_g, DECIMALS_MASS),
            before_g=round(before_g, DECIMALS_MASS),
            after_g=round(after_g, DECIMALS_MASS),
            temp_c=round(temp_c, 1),
            soil_dry_g=soil_dry_g,
            ash_g=ash_g_val,
            mass_lost_g=mass_lost_g,
            loi_pct=loi_pct,
        ))

    loi_values = [r.loi_pct for r in reps]
    mean_loi   = round(sum(loi_values) / len(loi_values), DECIMALS_PCT)

    if len(reps) > 1:
        variance = sum((v - mean_loi) ** 2 for v in loi_values) / (len(loi_values) - 1)
        std_loi: float | None = round(math.sqrt(variance), DECIMALS_PCT)
    else:
        std_loi = None

    return LOIResult(
        replicates=reps,
        mean_loi_pct=mean_loi,
        std_loi_pct=std_loi,
    )
