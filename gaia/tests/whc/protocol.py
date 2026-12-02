"""
Water Holding Capacity — protocol metadata.

Single source of truth for every constant, label, and guidance step
that the WHC UI and PDF consume. No Qt imports, no I/O — pure data.

Scope:
  - Gravity-drainage method (funnel + filter paper over graduated cylinder)
  - Variable replicates: 1–6 per session (user adds/removes at data-entry time)
  - V1 (water added): editable default of 50.0 mL
  - V2 (volume drained and collected): read from graduated cylinder
  - WHC (%) = (V1 − V2) / soil_g × 100
  - 60 % WHC target = WHC × 0.6  [incubation moisture adjustment]
"""

from __future__ import annotations

# Test identity — matches tests_catalog.py
TEST_ID   = "whc"
TEST_CODE = "WHC"
ASTM_REF  = "Lab Internal Method"

# Editable default for the initial water volume added (mL).
DEFAULT_V1_ML = 50.0

# Decimal precision for display and reporting.
DECIMALS_VOL  = 2
DECIMALS_MASS = 2
DECIMALS_PCT  = 2


# -----------------------------------------------------------------------------
# Guidance text
# -----------------------------------------------------------------------------

def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the WHC data-entry form."""
    return [
        "1 · Weigh oven-dried soil sample; record as Soil Mass (g).",
        "2 · Set up filtration: place filter paper in funnel over a graduated cylinder.",
        "3 · Transfer the soil into the funnel.",
        "4 · Add 50 mL of distilled water (V1). Re-wet if absorption is uneven.",
        "5 · Seal the funnel to minimise evaporation.",
        "6 · Leave overnight at room temperature (~12 h) to allow gravity drainage.",
        "7 · Next morning, record the volume of water collected in the cylinder (V2, mL).",
        "8 · WHC (%) = (V1 – V2) / soil_g × 100",
        "   60% WHC target = WHC × 0.6  [for incubation moisture adjustment]",
    ]
