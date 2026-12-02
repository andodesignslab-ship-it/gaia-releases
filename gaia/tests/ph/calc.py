"""
pH (ASTM D4972) — calculation engine.

Pure functions. No Qt, no I/O. pH values are read directly from the
meter; the only computation is a simple arithmetic mean across replicates.

Inputs structure:
    {
        "water_runs": [
            {"soil_mass_g": float, "water_volume_ml": float,
             "ph_reading": float},
            ...  # 1–3 entries
        ],
        "cacl2_enabled": bool,
        "cacl2_runs": [
            {"soil_mass_g": float, "cacl2_volume_ml": float,
             "ph_reading": float},
            ...  # 1–3 entries, omit or [] when cacl2_enabled is False
        ],
    }

Results are reported to 0.01 (PH_DECIMALS = 2).
No tolerance flagging — all readings are accepted as-is per spec.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .protocol import PH_DECIMALS


# -----------------------------------------------------------------------------
# Result container
# -----------------------------------------------------------------------------

@dataclass
class PHResult:
    """pH outputs for one sample session.

    Both CaCl₂ fields are None when the CaCl₂ group is disabled.
    """
    ph_water_runs: list[float]
    ph_water_avg: float
    ph_cacl2_runs: list[float] | None   # None  → CaCl₂ not performed
    ph_cacl2_avg: float | None          # None  → CaCl₂ not performed

    def to_dict(self) -> dict[str, Any]:
        return {
            "ph_water_runs": self.ph_water_runs,
            "ph_water_avg": self.ph_water_avg,
            "ph_cacl2_runs": self.ph_cacl2_runs,
            "ph_cacl2_avg": self.ph_cacl2_avg,
        }


# -----------------------------------------------------------------------------
# Computation
# -----------------------------------------------------------------------------

def compute_ph(inputs: dict[str, Any]) -> PHResult:
    """Compute average pH for water and optional CaCl₂ groups.

    Raises ValueError if water_runs is missing or empty.
    """
    water_runs = inputs.get("water_runs") or []
    if not water_runs:
        raise ValueError("At least one water pH run is required.")

    water_readings = [float(r["ph_reading"]) for r in water_runs]
    water_avg = round(sum(water_readings) / len(water_readings), PH_DECIMALS)

    cacl2_enabled = bool(inputs.get("cacl2_enabled", False))
    cacl2_runs = inputs.get("cacl2_runs") or []

    if cacl2_enabled and cacl2_runs:
        cacl2_readings: list[float] | None = [
            float(r["ph_reading"]) for r in cacl2_runs
        ]
        cacl2_avg: float | None = round(
            sum(cacl2_readings) / len(cacl2_readings), PH_DECIMALS
        )
    else:
        cacl2_readings = None
        cacl2_avg = None

    return PHResult(
        ph_water_runs=water_readings,
        ph_water_avg=water_avg,
        ph_cacl2_runs=cacl2_readings,
        ph_cacl2_avg=cacl2_avg,
    )
