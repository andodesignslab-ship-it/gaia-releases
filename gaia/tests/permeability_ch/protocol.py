"""
Permeability — Constant Head — protocol metadata.

Pure data. No Qt, no I/O.

Scope:
  - ASTM D2434: steady-state flow through coarse-grained soils
  - Darcy's law: k = Q·L / (A·h·t)
      Q = volume collected (cm³)  L = specimen length (cm)
      A = cross-sectional area    h = head difference (cm)
      t = collection time (s)     k = hydraulic conductivity (cm/s)
  - Temperature correction to 20 °C: k₂₀ = k_T × (μ_T / μ₂₀)
"""

from __future__ import annotations

TEST_ID   = "perm_ch"
TEST_CODE = "PERM·CH"
ASTM_REF  = "ASTM D2434"

DEFAULT_TEMP_C = 20.0

DECIMALS_K    = 6
DECIMALS_LEN  = 2
DECIMALS_VOL  = 2
DECIMALS_TIME = 1


def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the Constant Head data-entry form."""
    return [
        "1 · Prepare specimen: dry, sieve if required, compact in permeameter at target density.",
        "2 · Measure specimen diameter (d) and length (L); record both.",
        "3 · Saturate specimen from the bottom up; allow at least 30 min for de-airing.",
        "4 · Connect constant-head apparatus and establish steady-state flow.",
        "5 · Confirm head difference (h) is stable across the specimen.",
        "6 · Collect effluent for a timed interval (t); measure volume (Q in mL = cm³).",
        "7 · Record water temperature (°C) — used for viscosity correction to 20 °C.",
        "8 · Repeat at least 3 trials; vary head or collection duration as needed.",
        "9 · k_T (cm/s) = Q·L / (A·h·t);  k₂₀ = k_T × (μ_T / μ₂₀).",
    ]
