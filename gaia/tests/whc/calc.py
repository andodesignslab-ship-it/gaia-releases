"""
Water Holding Capacity — calculation engine.

Pure functions. No Qt, no I/O.

Inputs structure:
    {
        "replicates": [
            {"soil_g": float, "v1_ml": float, "v2_ml": float},
            ...  # 1–6 entries
        ],
        "notes": "...",
    }

Per replicate:
    v_retained_ml = v1_ml - v2_ml
    whc_pct       = v_retained_ml / soil_g * 100
    whc_60_pct    = whc_pct * 0.6

Summary:
    mean_whc_pct  = arithmetic mean of whc_pct across replicates
    std_whc_pct   = sample std dev (None when only 1 replicate)
    whc_60_pct    = mean_whc_pct * 0.6
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .protocol import DECIMALS_PCT, DECIMALS_VOL


# -----------------------------------------------------------------------------
# Result containers
# -----------------------------------------------------------------------------

@dataclass
class WHCReplicate:
    """Per-replicate WHC outputs."""
    rep_id:        int
    soil_g:        float
    v1_ml:         float
    v2_ml:         float
    v_retained_ml: float
    whc_pct:       float
    whc_60_pct:    float

    def to_dict(self) -> dict[str, Any]:
        return {
            "rep_id":        self.rep_id,
            "soil_g":        self.soil_g,
            "v1_ml":         self.v1_ml,
            "v2_ml":         self.v2_ml,
            "v_retained_ml": self.v_retained_ml,
            "whc_pct":       self.whc_pct,
            "whc_60_pct":    self.whc_60_pct,
        }


@dataclass
class WHCResult:
    """Session-level WHC summary."""
    replicates:   list[WHCReplicate]
    mean_whc_pct: float
    std_whc_pct:  float | None   # None when only 1 replicate
    whc_60_pct:   float          # mean_whc_pct * 0.6

    def to_dict(self) -> dict[str, Any]:
        return {
            "replicates":   [r.to_dict() for r in self.replicates],
            "mean_whc_pct": self.mean_whc_pct,
            "std_whc_pct":  self.std_whc_pct,
            "whc_60_pct":   self.whc_60_pct,
        }


# -----------------------------------------------------------------------------
# Computation
# -----------------------------------------------------------------------------

def compute_whc(inputs: dict[str, Any]) -> WHCResult:
    """Compute WHC per replicate and session summary.

    Raises ValueError for any validation failure so callers can show a
    user-facing message without catching unexpected exceptions.
    """
    raw_reps = inputs.get("replicates") or []
    if not raw_reps:
        raise ValueError("At least one replicate is required.")

    reps: list[WHCReplicate] = []
    for i, r in enumerate(raw_reps, 1):
        soil_g = float(r["soil_g"])
        v1_ml  = float(r["v1_ml"])
        v2_ml  = float(r["v2_ml"])

        if soil_g <= 0:
            raise ValueError(f"Replicate {i}: soil mass must be > 0 g.")
        if v1_ml <= 0:
            raise ValueError(f"Replicate {i}: V1 must be > 0 mL.")
        if v2_ml < 0:
            raise ValueError(f"Replicate {i}: V2 cannot be negative.")
        if v2_ml > v1_ml:
            raise ValueError(
                f"Replicate {i}: V2 ({v2_ml} mL) cannot exceed V1 ({v1_ml} mL)."
            )

        v_retained = round(v1_ml - v2_ml, DECIMALS_VOL)
        whc_pct    = round(v_retained / soil_g * 100, DECIMALS_PCT)
        whc_60     = round(whc_pct * 0.6, DECIMALS_PCT)

        reps.append(WHCReplicate(
            rep_id=i,
            soil_g=round(soil_g, 2),
            v1_ml=round(v1_ml, 2),
            v2_ml=round(v2_ml, 2),
            v_retained_ml=v_retained,
            whc_pct=whc_pct,
            whc_60_pct=whc_60,
        ))

    whc_values   = [r.whc_pct for r in reps]
    mean_whc     = round(sum(whc_values) / len(whc_values), DECIMALS_PCT)
    whc_60_mean  = round(mean_whc * 0.6, DECIMALS_PCT)

    if len(reps) > 1:
        variance = sum((v - mean_whc) ** 2 for v in whc_values) / (len(whc_values) - 1)
        std_whc: float | None = round(math.sqrt(variance), DECIMALS_PCT)
    else:
        std_whc = None

    return WHCResult(
        replicates=reps,
        mean_whc_pct=mean_whc,
        std_whc_pct=std_whc,
        whc_60_pct=whc_60_mean,
    )
