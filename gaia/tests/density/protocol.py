"""
Density (ASTM D7263-21 Method A) — protocol metadata.

Single source of truth for every field, unit, and constant that the
Density UI and PDF consume. No Qt imports, no I/O — pure data.

Scope of this build (Proctor curve fitting deferred):
  - ρ_wet via specimen ring (cylinder / rectangular / known volume)
  - ρ_d   computed from ρ_wet + w pulled from MC
  - ρ_d,max vibratory (D4253), separate sub-sample, mold from registry
  - ρ_d,min vibratory (D4254), same-mold-as-max OR custom inline mold
  - ρ_d,tmax computed from Gs pulled from SG test
  - Relative density Dr when ρ_d + ρ_d,min + ρ_d,max are all present
"""

from __future__ import annotations

from dataclasses import dataclass

# Test identity — matches tests_catalog.py
TEST_ID = "density"
TEST_CODE = "DEN"
ASTM_REF = "ASTM D7263-21"

# Reference density of water at 20 °C (g/cm³). Used for theoretical
# max dry density: ρ_d,tmax = Gs × ρ_water. We use the same constant
# everywhere so MC / Density / SG never disagree on this number.
RHO_WATER_20C: float = 0.99821

# Balance readability required for density work — same as MC.
BALANCE_READABILITY_G: float = 0.01


@dataclass(frozen=True)
class FieldSpec:
    """UI/report metadata for one input. Same shape as MC's FieldSpec."""
    key: str
    label: str
    unit: str = ""
    hint: str = ""
    required: bool = True
    min_value: float | None = None
    max_value: float | None = None
    decimals: int = 2


# -----------------------------------------------------------------------------
# Section 01 — Wet bulk density (always filled)
# -----------------------------------------------------------------------------

# Specimen-ring geometry modes — exactly the same UX as MC's volumetric
# section, reused for symmetry. Technicians already know it.
@dataclass(frozen=True)
class GeometryMode:
    key: str
    label: str
    fields: tuple[str, ...]


GEOMETRY_MODES: tuple[GeometryMode, ...] = (
    GeometryMode(
        key="cylinder",
        label="Cylinder — ID × height",
        fields=("ring_inner_diameter_cm", "ring_height_cm"),
    ),
    GeometryMode(
        key="rectangular",
        label="Rectangular — L × W × H",
        fields=("ring_length_cm", "ring_width_cm", "ring_height_cm"),
    ),
    GeometryMode(
        key="known_volume",
        label="Known volume (direct mL)",
        fields=("known_volume_ml",),
    ),
)

GEOMETRY_FIELD_SPECS: dict[str, FieldSpec] = {
    "ring_inner_diameter_cm": FieldSpec(
        "ring_inner_diameter_cm", "Inner diameter", "cm",
        decimals=3, min_value=0.0,
    ),
    "ring_height_cm": FieldSpec(
        "ring_height_cm", "Height", "cm",
        decimals=3, min_value=0.0,
    ),
    "ring_length_cm": FieldSpec(
        "ring_length_cm", "Length", "cm",
        decimals=3, min_value=0.0,
    ),
    "ring_width_cm": FieldSpec(
        "ring_width_cm", "Width", "cm",
        decimals=3, min_value=0.0,
    ),
    "known_volume_ml": FieldSpec(
        "known_volume_ml", "Known volume", "mL",
        decimals=3, min_value=0.0,
    ),
}


WET_BULK_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="sub_specimen_label",
        label="Sub-specimen label",
        hint="Free-form tag (e.g. 'primary', 'S-001a'). Distinguishes "
             "this measurement if multiple runs are made on the same sample.",
        required=False,
        decimals=0,  # irrelevant — it's text
    ),
    FieldSpec(
        key="ring_mass_empty_g",
        label="Ring mass (empty)",
        unit="g",
        hint="Clean, dry ring before trimming the specimen into it.",
        min_value=0.0,
    ),
    FieldSpec(
        key="ring_plus_wet_soil_g",
        label="Ring + wet soil",
        unit="g",
        hint="After trimming flush with the top and bottom of the ring.",
        min_value=0.0,
    ),
)


# -----------------------------------------------------------------------------
# Section 03 — Maximum dry density (vibratory, D4253)
# -----------------------------------------------------------------------------

MAX_DENSITY_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="max_sub_specimen_label",
        label="Sub-specimen label (max)",
        hint="Max-density determinations are always on a separate sub-sample.",
        required=False,
        decimals=0,
    ),
    FieldSpec(
        key="max_mold_volume_cm3",
        label="Mold volume",
        unit="cm³",
        hint="Entered per run — vibratory molds are recalibrated routinely. "
             "Standard D4253 molds are 2830 cm³ (0.100 ft³) or 14,200 cm³ (0.500 ft³).",
        min_value=0.0,
        decimals=3,
    ),
    FieldSpec(
        key="max_mass_mold_plus_dry_soil_g",
        label="Mold + compacted dry soil",
        unit="g",
        min_value=0.0,
    ),
)


# -----------------------------------------------------------------------------
# Section 04 — Minimum dry density (vibratory, D4254)
# -----------------------------------------------------------------------------

# The mold-source radio behaviour (same-as-max vs custom) is handled
# in the UI; only the custom-mold fields appear here as field specs.
# For the "same-as-max" path we pull max_mold_volume_ml and the max
# mold's empty mass from the registered equipment.

MIN_DENSITY_CUSTOM_MOLD_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="min_custom_mold_volume_cm3",
        label="Custom mold volume",
        unit="cm³",
        min_value=0.0,
        decimals=3,
    ),
    FieldSpec(
        key="min_custom_mold_mass_empty_g",
        label="Custom mold mass (empty)",
        unit="g",
        min_value=0.0,
    ),
)

MIN_DENSITY_MASS_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="min_sub_specimen_label",
        label="Sub-specimen label (min)",
        hint="Leave blank if using the same specimen as ρ_wet.",
        required=False,
        decimals=0,
    ),
    FieldSpec(
        key="min_mass_mold_plus_loose_soil_g",
        label="Mold + loosely-placed dry soil",
        unit="g",
        min_value=0.0,
    ),
)


# -----------------------------------------------------------------------------
# Sanity ranges — not enforced hard, surfaced as warnings.
# -----------------------------------------------------------------------------

# Bulk densities outside this range strongly suggest a data-entry error.
# Real soils span ~0.8 (peat) to ~2.5 (dense gravel) g/cm³ for ρ_d.
BULK_DENSITY_SANE_RANGE = (0.5, 3.0)


# -----------------------------------------------------------------------------
# Guidance text
# -----------------------------------------------------------------------------

def procedure_guidance() -> list[str]:
    """Stepwise procedure shown in the Density data-entry form.

    References: ASTM D2216 (MC pull), D7263 (ρ_wet, ρ_d),
    D4253 (max index density), D4254 (min index density).
    """
    return [
        "Wet bulk density (ρ_wet):",
        "  1. Record the empty ring mass.",
        "  2. Drive or trim the ring into the specimen; trim flush at "
        "     both ends.",
        "  3. Weigh the ring + moist specimen immediately.",
        "  4. Record ring geometry (or use a pre-calibrated known volume).",
        "",
        "Dry bulk density (ρ_d):",
        "  5. A separate Moisture Content record for this sample supplies "
        "     the gravimetric water content w. If MC hasn't been run yet, "
        "     ρ_d is left blank until it is — ρ_wet is still saved.",
        "",
        "Maximum dry density (ρ_d,max — D4253, Method 1A, dry):",
        "  6. Use oven-dried cohesionless soil on a separate sub-sample.",
        "  7. Fill the mold (typically 2830 cm³) in lifts. Place the "
        "     surcharge base plate and guide sleeve, then lower the "
        "     surcharge weight (sized to apply ~14 kPa / 2 psi over the "
        "     soil surface).",
        "  8. Vibrate on an electromagnetic vertically-vibrating table for "
        "     8 minutes at 60 Hz (or 12 minutes at 50 Hz) with a double "
        "     amplitude of 0.013 ± 0.002 in (0.33 ± 0.05 mm).",
        "  9. Remove the surcharge and sleeve; trim the soil flush with "
        "     the top of the mold; weigh mold + compacted dry soil.",
        "",
        "Minimum dry density (ρ_d,min — D4254, Method A):",
        " 10. Pour oven-dried soil into a mold of known volume using a "
        "     funnel or hand scoop, holding the discharge ~25 mm above "
        "     the rising surface. Do NOT compact, drop, vibrate, or jar "
        "     the mold during placement.",
        " 11. When the mold is overfilled, gently strike off the top "
        "     flush with a straightedge using a single, light pass.",
        " 12. Weigh mold + loosely-placed dry soil. The same mold used "
        "     for max-density is typical, but a different one can be used.",
    ]