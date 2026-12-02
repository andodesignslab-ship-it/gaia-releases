"""
Moisture Content (ASTM D2216) — protocol metadata.

This module is the single source of truth for what the test requires.
Both the UI (Part B) and the PDF report (Part C) read from here so
field labels, units, and guidance are never duplicated.

Contains no Qt imports and no I/O — pure constants and dataclasses.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# Test identity — matches the id in gaia/tests_catalog.py.
TEST_ID = "moisture"
TEST_CODE = "MC"
ASTM_REF = "ASTM D2216"

# Maximum oven temperature per soil type. The app surfaces these as
# guidance, not as enforcement — the technician records the actual
# temperature used, and the app flags any deviation.
MAX_OVEN_TEMP_C: dict[str, float] = {
    "mineral": 110.0,
    "organic": 80.0,
}

# D2216 constant-mass criterion: two successive dry weighings must
# differ by less than 0.1 % of the second weighing to declare the
# specimen dry. See §9.1.3. We expose this as a constant so the UI
# and the calc engine agree on the threshold.
CONSTANT_MASS_TOLERANCE: float = 0.001   # 0.1 %

# D2216 § 5 — balance readability required for accurate water content.
BALANCE_READABILITY_G: float = 0.01

# Reference density of water at 20 °C (g/cm³), from D854 Table 2.
# Used for volumetric water content: θ_v = w × (ρ_d / ρ_water).
RHO_WATER_20C: float = 0.99821


@dataclass(frozen=True)
class FieldSpec:
    """Metadata for one input field.

    Used by the UI to render labels, units, hints, and ranges, and by
    the calc engine to validate. Having a single declarative list means
    renaming a field or changing a unit touches only this file.
    """
    key: str                 # matches the inputs dict key
    label: str               # displayed label
    unit: str = ""           # e.g. "g", "°C", "cm"
    hint: str = ""           # italic hint under the field
    required: bool = True    # must be present to submit
    min_value: float | None = None
    max_value: float | None = None
    decimals: int = 2        # display precision (g values → 0.01)


# -----------------------------------------------------------------------------
# Required masses — the core of D2216.
# -----------------------------------------------------------------------------

MASS_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="m_tare_g",
        label="Tare mass (container empty)",
        unit="g",
        hint="Clean, dry, empty container.",
        min_value=0.0,
    ),
    FieldSpec(
        key="m_cws_g",
        label="Container + wet soil",
        unit="g",
        hint="Weigh immediately after sampling to avoid moisture loss.",
        min_value=0.0,
    ),
    FieldSpec(
        key="m_cds_g",
        label="Container + dry soil",
        unit="g",
        hint="After oven drying to constant mass and cooling in a desiccator.",
        min_value=0.0,
    ),
)


# -----------------------------------------------------------------------------
# Drying conditions — recorded for audit, used for soil-type cross-check.
# -----------------------------------------------------------------------------

DRYING_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="oven_temp_c",
        label="Oven temperature used",
        unit="°C",
        hint="Actual setpoint used, not the protocol default.",
        min_value=0.0,
        max_value=300.0,
        decimals=1,
    ),
    # Drying start / end timestamps and technician are captured directly
    # in the dialog (not FieldSpec-driven) because their widgets are
    # different (QDateTimeEdit, QComboBox) from the numeric spin boxes
    # used for the rest.
)


# -----------------------------------------------------------------------------
# Optional constant-mass verification — second dry reading.
# -----------------------------------------------------------------------------

CONSTANT_MASS_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        key="m_cds_g_verify",
        label="Container + dry soil (verification)",
        unit="g",
        hint="Weighing after additional drying. Must differ from the first by < 0.1 % to confirm constant mass.",
        required=False,
        min_value=0.0,
    ),
)


# -----------------------------------------------------------------------------
# Volumetric section — only used when the user provides geometry or pulls
# bulk density from a Density test result for the same sample.
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class GeometryMode:
    key: str
    label: str
    # Field keys needed for this mode. Values are stored in the inputs
    # dict under these exact keys.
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


# -----------------------------------------------------------------------------
# Guidance text — what the UI shows as on-screen procedure reminders.
# -----------------------------------------------------------------------------

def procedure_guidance(soil_type: str) -> list[str]:
    """Return the stepwise procedure lines shown in the data-entry form.

    Ordered the way the technician performs them. The soil type switches
    the oven-temp callout; everything else is shared.
    """
    max_temp = MAX_OVEN_TEMP_C.get(soil_type, MAX_OVEN_TEMP_C["mineral"])
    return [
        "1. Weigh and record the empty, dry container (Tare).",
        "2. Add the field-moist specimen; weigh and record container + wet soil immediately.",
        f"3. Dry in an oven at ≤ {max_temp:.0f} °C ({soil_type} soil).",
        "4. Dry to constant mass. Cool in a desiccator to prevent re-absorption of moisture.",
        "5. Weigh and record container + dry soil.",
        "6. (Optional) Weigh again after additional drying to verify constant mass (< 0.1 % change).",
    ]