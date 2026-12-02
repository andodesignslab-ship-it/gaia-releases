"""
pH (ASTM D4972) — protocol metadata.

Single source of truth for every constant, label, and guidance step
that the pH UI and PDF consume. No Qt imports, no I/O — pure data.

Scope:
  - pH in reagent water (always)
  - pH in 0.01 M CaCl₂ solution (optional toggle)
  - 1 to 3 replicate runs per group (session-level replicate count)
  - Suspension ratio: 1:1 by mass (ASTM D4972 fixed)
  - pH values read directly by the meter; reported to 0.01
"""

from __future__ import annotations

# Test identity — matches tests_catalog.py
TEST_ID = "ph"
TEST_CODE = "pH"
ASTM_REF = "ASTM D4972"

# Equipment registry kind for pH meters.
PH_METER_KIND = "ph_meter"

# Suspension ratio — fixed per ASTM D4972 (equal masses of soil and solution).
SUSPENSION_RATIO_LABEL = "1:1 (equal masses, ASTM D4972)"

# Maximum replicate runs allowed per group (water or CaCl₂).
MAX_REPLICATES = 3

# pH decimal precision for reporting and display.
PH_DECIMALS = 2


# -----------------------------------------------------------------------------
# Guidance text
# -----------------------------------------------------------------------------

def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the pH data-entry form.

    Sourced verbatim from the lab's D4972 procedure specification.
    """
    return [
        "1 · PREPARATION OF THE SAMPLE",
        "  1. Air-dry the soil sample at room temperature.",
        "  2. Pass through a 2.00 mm (No. 10) sieve. Discard any particles",
        "     larger than 2.0 mm, or note them as an exception in the report.",
        "  3. Weigh out a representative 10–20 g portion into a glass or",
        "     plastic beaker.",
        "",
        "2 · CREATING THE SOIL SUSPENSION",
        "  4. Water test: add an equal mass of distilled water to the soil",
        "     (1:1 ratio by mass, e.g. 20 g water to 20 g soil).",
        "  5. CaCl₂ test (optional): add an equal mass of 0.01 M CaCl₂",
        "     solution instead of distilled water.",
        "  6. Stir the slurry thoroughly. Continue stirring at regular",
        "     intervals for exactly 1 hour to reach equilibrium.",
        "",
        "3 · CALIBRATION OF THE pH METER",
        "  7. Standardize the meter and electrode using at least two buffer",
        "     solutions that bracket the expected pH range (e.g. pH 4.01",
        "     and pH 7.00).",
        "  8. Match the temperature of the buffer solutions and the soil",
        "     suspension (within 1–2 °C of each other). Set the meter's",
        "     temperature compensation accordingly.",
        "",
        "4 · MEASUREMENT",
        "  9. Ensure the sample temperature is stable. Insert the electrode",
        "     into the partially settled soil-water supernatant.",
        " 10. Gently swirl or stir the suspension, then allow the reading",
        "     to stabilize. Record the pH value as read directly by the meter.",
        " 11. Rinse the electrode thoroughly with distilled water between",
        "     different samples to prevent cross-contamination.",
    ]
