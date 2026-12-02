"""
Hydrometer analysis (ASTM D7928) — protocol metadata.

Single source of truth for every constant, label, and guidance step
that the hydrometer UI and PDF consume. No Qt imports, no I/O — pure data.

Scope:
  - ASTM D7928-17 method
  - Supports both 151H (specific-gravity scale) and 152H (g/L scale) hydrometers
  - 8-time reading schedule per ASTM (1, 2, 4, 15, 30, 60, 240, 1440 min)
  - Gs pulled from SG record or entered manually
  - Dry mass from companion water-content specimen or entered manually
  - USDA texture triangle classification (clay/silt/sand)
"""

from __future__ import annotations

# Test identity — matches tests_catalog.py
TEST_ID = "hydrometer"
TEST_CODE = "Hydrometer"
ASTM_REF = "ASTM D7928"

# Equipment registry kinds
HYDROMETER_KIND = "hydrometer"
SED_CYLINDER_KIND = "sed_cylinder"

# ASTM D7928 standard reading time schedule (minutes)
READING_TIMES_MIN: list[int] = [1, 2, 4, 15, 30, 60, 240, 1440]

# Fixed suspension volume — sedimentation cylinder filled to 1000 mL mark
VSP_CM3: float = 1000.0

# Dispersant: sodium hexametaphosphate per ASTM D7928
DISPERSANT_MASS_G: float = 5.0

# ---------------------------------------------------------------------------
# Physical constants — ASTM D7928-17, used verbatim in Eqs (8), (9), (11)
# ---------------------------------------------------------------------------
MU_G_CM_S: float = 0.0100        # dynamic viscosity of water at 20 °C, g/(cm·s)
RHO_W_G_CM3: float = 0.99821     # density of water at 20 °C, g/cm³  (Table A1.1)
G_CM_S2: float = 980.7           # gravitational acceleration, cm/s²
RHO_C_G_CM3: float = 0.99821     # calibration fluid density at 20 °C, g/cm³  (Eq 8)

# ---------------------------------------------------------------------------
# Scale extents for effective-depth interpolation (Eq 10)
# These are fixed design values for standard ASTM hydrometer types.
# ---------------------------------------------------------------------------
R1_151H: float = 1.000    # specific-gravity reading at top of 151H scale
R2_151H: float = 1.060    # specific-gravity reading at bottom of 151H scale
R1_152H: float = 0.0      # g/L reading at top of 152H scale
R2_152H: float = 60.0     # g/L reading at bottom of 152H scale

# Decimal precision
DECIMALS_D: int = 4    # particle diameter, mm
DECIMALS_N: int = 1    # percent finer, %

# USDA texture boundaries (mm) — from USDA Soil Survey Manual
USDA_CLAY_MAX_MM: float = 0.002
USDA_SILT_MAX_MM: float = 0.050


# ---------------------------------------------------------------------------
# Guidance text
# ---------------------------------------------------------------------------

def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the hydrometer data-entry form.

    Sourced verbatim from Felip's D7928 lab protocol document.
    """
    return [
        "1 · SAMPLE PREPARATION",
        "  1. Pass soil through a No. 10 (2.00 mm) sieve.",
        "  2. Weigh out 50 g of material passing the No. 10 sieve.",
        "  3. Place sample in a mixing container. Add 125 mL of dispersant",
        "     solution (5.0 g sodium hexametaphosphate per 1000 mL distilled water).",
        "  4. Allow to soak overnight (minimum 16 hours).",
        "",
        "2 · MIXING",
        "  5. Transfer the slurry into the sedimentation cylinder.",
        "  6. Fill to the 1000 mL mark with distilled water.",
        "  7. Mix by the tipping method: cap and invert the cylinder end-over-end",
        "     for 30 seconds to achieve uniform suspension.",
        "",
        "3 · COMPANION MEASUREMENTS",
        "  8. Record the dry mass of the sample: use the companion water-content",
        "     specimen weighed at the same time. If unavailable, enter manually.",
        "  9. Record the specific gravity of solids (Gs): pull from the project's",
        "     SG record for this sample. If unavailable, enter manually.",
        "",
        "4 · HYDROMETER READINGS",
        " 10. Set the cylinder upright at time zero (immediately after mixing stops).",
        " 11. At each reading time (1, 2, 4, 15, 30, 60, 240, 1440 min), gently",
        "     insert the hydrometer and record the reading at the bottom of the",
        "     meniscus. Record the suspension temperature from one cylinder",
        "     (apply to all cylinders at that time).",
        " 12. Between readings, carefully remove the hydrometer and rinse with",
        "     distilled water.",
        " 13. For the 1440-minute reading, insert the hydrometer gently 25 s",
        "     before the reading time.",
        "",
        "5 · CALCULATION",
        " 14. Apply meniscus correction (Cm), temperature correction (rd,m),",
        "     effective depth (Hm), and Stokes equation (Dm) per ASTM D7928-17.",
        " 15. Report percent finer (Nm) and particle diameter (Dm) for each",
        "     reading time. Classify texture using the USDA triangle.",
    ]
