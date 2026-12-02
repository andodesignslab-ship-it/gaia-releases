"""
Loss on Ignition — protocol metadata.

Single source of truth for every constant, label, and guidance step
that the LOI UI and PDF consume. No Qt imports, no I/O — pure data.

Scope:
  - ASTM D2974: oven-dry soil ignited in a crucible at 550 °C (default)
  - Variable replicates: 1–N per session (user adds/removes at data-entry time)
  - LOI (%) = (before_g - after_g) / (before_g - tare_g) * 100
  - Represents organic matter + carbonate content lost on ignition
"""

from __future__ import annotations

# Test identity — matches tests_catalog.py
TEST_ID   = "loi"
TEST_CODE = "LOI"
ASTM_REF  = "ASTM D2974"

# Default ignition temperature (°C).
DEFAULT_TEMP_C = 550.0

# Decimal precision for display and reporting.
DECIMALS_MASS = 2
DECIMALS_PCT  = 2
DECIMALS_TEMP = 1


# -----------------------------------------------------------------------------
# Guidance text
# -----------------------------------------------------------------------------

def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the LOI data-entry form."""
    return [
        "1 · Oven-dry soil at 105 °C to constant mass; cool in desiccator.",
        "2 · Weigh crucible (tare_g) and record the tare mass.",
        "3 · Place oven-dried soil in crucible; weigh crucible + soil (before_g).",
        "4 · Place loaded crucibles in muffle furnace.",
        "5 · Ignite at 550 °C (or specified temp_c) for ≥ 4 hours.",
        "6 · Switch off furnace; allow crucibles to cool to ~200 °C inside furnace.",
        "7 · Transfer to desiccator; cool to room temperature (~30 min).",
        "8 · Weigh crucible + ash (after_g).",
        "9 · LOI (%) = (before_g − after_g) / (before_g − tare_g) × 100",
    ]
