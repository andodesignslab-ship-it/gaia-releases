"""
Specific Gravity (ASTM D854 Method B) — protocol metadata.

Single source of truth for field definitions, constants, and the K
correction table used to convert Gs(t) to Gs(20 °C). No Qt imports,
no I/O — pure data.

Method B = pycnometer with de-aired soil slurry. De-airing is captured
as two independent checkboxes (vacuum, boiling) since labs often use
one, the other, or both. If neither is recorded the calc emits a
warning rather than refusing to compute.
"""

from __future__ import annotations

from dataclasses import dataclass

# Test identity — matches tests_catalog.py
TEST_ID = "specific_gravity"
TEST_CODE = "SG"
ASTM_REF = "ASTM D854 Method B"

# Balance readability assumed for SG. Same as MC/Density.
BALANCE_READABILITY_G: float = 0.01

# D854 §11.5: duplicate Gs(20°C) determinations should agree within
# 0.06 units. When the user records ≥ 2 replicates, the calc engine
# flags a warning if the range exceeds this.
REPLICATE_TOLERANCE_GS = 0.06

# D854 §6.4: oven temperature for drying. Mineral soils may be dried
# at 110 ± 5 °C. We use the same convention as MC.
OVEN_TEMP_MINERAL_C = 110.0
OVEN_TEMP_ORGANIC_C = 80.0

# Tolerance for the start/end temperature delta. D854 doesn't define a
# strict number; ~1 °C is what most lab QA programs use.
TEMP_DELTA_WARNING_C = 1.0


@dataclass(frozen=True)
class FieldSpec:
    """UI/report metadata for one input. Same shape as MC/Density."""
    key: str
    label: str
    unit: str = ""
    hint: str = ""
    required: bool = True
    min_value: float | None = None
    max_value: float | None = None
    decimals: int = 2


# -----------------------------------------------------------------------------
# Per-run input fields. These appear inside each replicate row.
# -----------------------------------------------------------------------------

# Used when soil_prep == "dry"
RUN_FIELDS_DRY: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="m_s_g",
        label="Mass of dry soil (M_s)",
        unit="g",
        hint="Oven-dried specimen mass placed in the pycnometer.",
        min_value=0.0,
    ),
    FieldSpec(
        key="m_pw_t_g",
        label="Mass of pycnometer + water at test temp (M_pw,t)",
        unit="g",
        hint="Read from the pycnometer's calibration curve, or "
             "computed from calibrated Mp + Vp × ρ_water(t).",
        min_value=0.0,
    ),
    FieldSpec(
        key="m_pws_t_g",
        label="Mass of pycnometer + water + soil at test temp (M_pws,t)",
        unit="g",
        hint="Weigh after de-airing and after temperature has stabilised.",
        min_value=0.0,
    ),
    FieldSpec(
        key="temp_start_c",
        label="Temperature at start of test",
        unit="°C",
        hint="Temperature of the pycnometer-water-soil mixture before mass measurement.",
        min_value=15.0,
        max_value=30.0,
        decimals=1,
    ),
    FieldSpec(
        key="temp_end_c",
        label="Temperature at end of test",
        unit="°C",
        hint="Used for the K-factor lookup. D854 K-table covers 15–30 °C.",
        min_value=15.0,
        max_value=30.0,
        decimals=1,
    ),
)

# Used when soil_prep == "moist". M_s is replaced by M_moist + w.
RUN_FIELDS_MOIST: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="m_moist_g",
        label="Mass of moist soil (M_moist)",
        unit="g",
        hint="Mass of the moist soil placed in the pycnometer.",
        min_value=0.0,
    ),
    # w_pct is captured separately at the record level (pulled from MC
    # or entered manually), not per-run.
)


# -----------------------------------------------------------------------------
# D854 Table 1 — temperature correction factor K
# -----------------------------------------------------------------------------
# K converts Gs(t) to Gs(20 °C):  Gs(20°C) = K × Gs(t)
# K = ρ_w(t) / ρ_w(20°C)
#
# Values in 0.5 °C steps from 15 °C to 30 °C. Linear interpolation
# between table entries when the test temperature falls between rows.
# Source: ASTM D854 Table 1 (rounded to 5 significant figures).
# -----------------------------------------------------------------------------

K_TABLE: dict[float, float] = {
    15.0: 1.00090,
    15.5: 1.00081,
    16.0: 1.00071,
    16.5: 1.00061,
    17.0: 1.00050,
    17.5: 1.00039,
    18.0: 1.00027,
    18.5: 1.00015,
    19.0: 1.00002,
    19.5: 0.99989,
    20.0: 0.99975,
    20.5: 0.99961,
    21.0: 0.99947,
    21.5: 0.99932,
    22.0: 0.99917,
    22.5: 0.99901,
    23.0: 0.99885,
    23.5: 0.99868,
    24.0: 0.99851,
    24.5: 0.99833,
    25.0: 0.99815,
    25.5: 0.99797,
    26.0: 0.99778,
    26.5: 0.99759,
    27.0: 0.99739,
    27.5: 0.99719,
    28.0: 0.99698,
    28.5: 0.99677,
    29.0: 0.99655,
    29.5: 0.99633,
    30.0: 0.99610,
}

K_TABLE_T_MIN = 15.0
K_TABLE_T_MAX = 30.0


def k_factor(temp_c: float) -> float | None:
    """Look up K for a given temperature with linear interpolation.

    Returns None when temp_c is outside the table's 15–30 °C range.
    Callers treat None as "out of range — can't apply temperature
    correction." The UI flags this; the calc surfaces a warning.
    """
    if temp_c is None:
        return None
    if temp_c < K_TABLE_T_MIN or temp_c > K_TABLE_T_MAX:
        return None
    # Find nearest table entries (round to 0.5 °C step).
    # The table is dense — direct lookup if temp aligns; otherwise
    # bracket and interpolate.
    if temp_c in K_TABLE:
        return K_TABLE[temp_c]
    # Find the two bracketing keys.
    sorted_keys = sorted(K_TABLE.keys())
    lower = max(k for k in sorted_keys if k < temp_c)
    upper = min(k for k in sorted_keys if k > temp_c)
    k_lo = K_TABLE[lower]
    k_hi = K_TABLE[upper]
    frac = (temp_c - lower) / (upper - lower)
    return k_lo + frac * (k_hi - k_lo)


# -----------------------------------------------------------------------------
# Guidance text — shown at the top of the SG data-entry dialog.
# -----------------------------------------------------------------------------

def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the data-entry form.

    Method B specifics: de-airing required (vacuum, boiling, or both).
    """
    return [
        "Sample preparation:",
        "  1. By default, use oven-dried soil. Toggle 'Moist soil' if "
        "     working with natural water content; w must come from MC "
        "     or be entered manually.",
        "  2. Record M_s (dry) for each replicate. For moist soil, "
        "     M_s is back-computed from M_moist and w.",
        "",
        "Pycnometer preparation:",
        "  3. Select a calibrated pycnometer (must be registered in "
        "     the equipment registry with Mp, Vp, and calibration date).",
        "  4. Place soil into the pycnometer; add distilled water to "
        "     ~75 % capacity.",
        "",
        "De-airing (Method B requires at least one):",
        "  5. Vacuum: apply vacuum to the pycnometer for ≥ 2 hours, "
        "     gently agitating periodically.",
        "  6. Boiling: gently boil the pycnometer-soil-water slurry "
        "     for ≥ 2 hours, with periodic agitation, then cool.",
        "  7. A combination of both is acceptable and often preferred "
        "     for fine soils.",
        "",
        "Measurement:",
        "  8. After de-airing, fill to the calibration mark with "
        "     temperature-equilibrated water. Record temperature.",
        "  9. Weigh M_pws,t. Record temperature again at end of weighing.",
        " 10. Compute Gs(t) and apply K from D854 Table 1 to get Gs(20°C).",
        "",
        "Replicates:",
        " 11. D854 §11.5: duplicate determinations should agree within "
        "     0.06 Gs units. GAIA flags a warning if the range exceeds "
        "     this when ≥ 2 replicates are recorded.",
    ]