"""
Moisture Content (ASTM D2216) — calculation engine.

Pure functions, no Qt, no I/O. Takes raw measurement dicts in and
returns a structured result dict. This is the module that would be
unit-tested if you ever add tests — nothing here depends on GAIA
infrastructure.

All masses are in grams, lengths in centimetres, volumes in millilitres
(which equal cm³ for water-scale geometry). Densities in g/cm³.

Reference equations (D2216 §9):
    M_w = M_cws - M_cds           (mass of water)
    M_s = M_cds - M_tare          (mass of dry soil)
    w   = 100 · M_w / M_s         (gravimetric water content, %)

Volumetric water content (when bulk density is known):
    θ_v = w × (ρ_d / ρ_water)     (%)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import pi
from typing import Any

from .protocol import (
    CONSTANT_MASS_TOLERANCE,
    RHO_WATER_20C,
    GEOMETRY_MODES,
)


# -----------------------------------------------------------------------------
# Result types
# -----------------------------------------------------------------------------

@dataclass
class MoistureResult:
    """Structured output of a moisture content calculation.

    All numeric fields are Optional so partial results (when only the
    core D2216 data is present, no geometry) are still returned rather
    than raising. Consumers render what's populated.
    """
    # Core — always computed when inputs are valid.
    mass_water_g: float
    mass_dry_soil_g: float
    mass_wet_soil_g: float
    gravimetric_water_content_pct: float

    # Constant-mass verification, only when second reading provided.
    constant_mass_verified: bool | None = None
    constant_mass_delta_pct: float | None = None

    # Geometry / bulk density — only when geometry or pulled density exists.
    volume_cm3: float | None = None
    wet_bulk_density_g_cm3: float | None = None
    dry_bulk_density_g_cm3: float | None = None
    volumetric_water_content_pct: float | None = None
    bulk_density_source: str | None = None   # "measured" | "from_density_test"

    # Warnings — human-readable notes the UI and PDF surface.
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        # Manual dict so we don't include the private default_factory
        # machinery — just the fields with their concrete values.
        return {
            "mass_water_g": self.mass_water_g,
            "mass_dry_soil_g": self.mass_dry_soil_g,
            "mass_wet_soil_g": self.mass_wet_soil_g,
            "gravimetric_water_content_pct": self.gravimetric_water_content_pct,
            "constant_mass_verified": self.constant_mass_verified,
            "constant_mass_delta_pct": self.constant_mass_delta_pct,
            "volume_cm3": self.volume_cm3,
            "wet_bulk_density_g_cm3": self.wet_bulk_density_g_cm3,
            "dry_bulk_density_g_cm3": self.dry_bulk_density_g_cm3,
            "volumetric_water_content_pct": self.volumetric_water_content_pct,
            "bulk_density_source": self.bulk_density_source,
            "warnings": list(self.warnings),
        }


# -----------------------------------------------------------------------------
# Core calculation
# -----------------------------------------------------------------------------

def compute_moisture(
    inputs: dict[str, Any],
    *,
    soil_type: str = "mineral",
    pulled_dry_bulk_density: float | None = None,
) -> MoistureResult:
    """Compute moisture content from a raw inputs dict.

    The inputs dict follows the FieldSpec keys in protocol.py:
      - m_tare_g, m_cws_g, m_cds_g: required masses
      - m_cds_g_verify: optional constant-mass verification
      - geometry: a dict describing the volume mode, optional
      - oven_temp_c: used only for warnings

    `pulled_dry_bulk_density` is an out-of-band channel for "I got
    ρ_d from the Density test for this sample." When provided, we
    skip the geometry-based volume calc and use this directly,
    tagging bulk_density_source = "from_density_test".

    Raises ValueError if the required masses are missing or produce
    a non-physical result (e.g. M_s ≤ 0, which means the container +
    dry soil weighs less than the container alone — bad data).
    """
    warnings: list[str] = []

    # ---- 1. Validate required masses ------------------------------------
    try:
        m_tare = float(inputs["m_tare_g"])
        m_cws = float(inputs["m_cws_g"])
        m_cds = float(inputs["m_cds_g"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"Missing or invalid required mass: {e}") from e

    # Ordering sanity: cws should be heaviest, cds middle, tare lightest.
    if not (m_tare < m_cds <= m_cws):
        # We don't refuse to compute — instead we produce a warning and
        # let the numbers speak for themselves. The UI will also catch
        # the pathological cases in validation before calling us.
        warnings.append(
            "Mass ordering looks suspicious: expected "
            "Tare < Dry < Wet. Re-check the weighings."
        )

    m_water = m_cws - m_cds
    m_dry_soil = m_cds - m_tare
    m_wet_soil = m_cws - m_tare

    if m_dry_soil <= 0:
        raise ValueError(
            f"Dry soil mass is {m_dry_soil:.4f} g; must be positive. "
            "Check that the container + dry soil weighs more than the tare."
        )

    w_pct = 100.0 * m_water / m_dry_soil

    # ---- 2. Constant-mass verification ----------------------------------
    verified: bool | None = None
    delta_pct: float | None = None
    if "m_cds_g_verify" in inputs and inputs["m_cds_g_verify"] not in (None, ""):
        try:
            m_cds_verify = float(inputs["m_cds_g_verify"])
        except (TypeError, ValueError):
            warnings.append("Constant-mass verification value wasn't a number; ignored.")
        else:
            # D2216 §9.1.3: the second weighing must be within 0.1 % of
            # the more recent weighing (i.e. the second one itself, to
            # avoid division-by-zero issues on borderline dry samples).
            if m_cds_verify > 0:
                delta_pct = 100.0 * abs(m_cds_verify - m_cds) / m_cds_verify
                verified = delta_pct < CONSTANT_MASS_TOLERANCE * 100
            else:
                warnings.append("Verification mass was zero or negative; ignored.")

    # ---- 3. Volume / bulk density ---------------------------------------
    volume_cm3: float | None = None
    rho_wet: float | None = None
    rho_dry: float | None = None
    theta_v: float | None = None
    bulk_source: str | None = None

    if pulled_dry_bulk_density is not None:
        # Pulled from Density test — trust it, skip geometry.
        rho_dry = float(pulled_dry_bulk_density)
        bulk_source = "from_density_test"
    else:
        geometry = inputs.get("geometry")
        if isinstance(geometry, dict) and geometry.get("mode"):
            volume_cm3 = _compute_volume(geometry)
            if volume_cm3 is not None and volume_cm3 > 0:
                rho_wet = m_wet_soil / volume_cm3
                rho_dry = m_dry_soil / volume_cm3
                bulk_source = "measured"
            else:
                warnings.append(
                    "Geometry was provided but volume came out to zero "
                    "or undefined. Check the dimensions."
                )

    if rho_dry is not None:
        # θ_v (%) = w (%) × (ρ_d / ρ_water)
        # Both w and θ are dimensionless ratios expressed as percent,
        # so no extra factor of 100 is needed.
        theta_v = w_pct * (rho_dry / RHO_WATER_20C)

    # ---- 4. Oven-temp warning -------------------------------------------
    oven_temp = inputs.get("oven_temp_c")
    if isinstance(oven_temp, (int, float)):
        from .protocol import MAX_OVEN_TEMP_C
        cap = MAX_OVEN_TEMP_C.get(soil_type, 110.0)
        if oven_temp > cap:
            warnings.append(
                f"Oven temperature {oven_temp:.1f} °C exceeds the "
                f"D2216 maximum of {cap:.0f} °C for {soil_type} soil."
            )

    return MoistureResult(
        mass_water_g=m_water,
        mass_dry_soil_g=m_dry_soil,
        mass_wet_soil_g=m_wet_soil,
        gravimetric_water_content_pct=w_pct,
        constant_mass_verified=verified,
        constant_mass_delta_pct=delta_pct,
        volume_cm3=volume_cm3,
        wet_bulk_density_g_cm3=rho_wet,
        dry_bulk_density_g_cm3=rho_dry,
        volumetric_water_content_pct=theta_v,
        bulk_density_source=bulk_source,
        warnings=warnings,
    )


def _compute_volume(geometry: dict[str, Any]) -> float | None:
    """Compute specimen volume in cm³ from a geometry dict.

    Expected structure:
        {"mode": "cylinder",    "ring_inner_diameter_cm": ..., "ring_height_cm": ...}
        {"mode": "rectangular", "ring_length_cm": ..., "ring_width_cm": ..., "ring_height_cm": ...}
        {"mode": "known_volume", "known_volume_ml": ...}

    Returns None when the mode is unknown or a required dimension is
    missing / non-positive. Callers treat None as "no valid geometry."
    """
    mode = geometry.get("mode")

    def _num(key: str) -> float | None:
        v = geometry.get(key)
        try:
            fv = float(v)
            return fv if fv > 0 else None
        except (TypeError, ValueError):
            return None

    if mode == "cylinder":
        d = _num("ring_inner_diameter_cm")
        h = _num("ring_height_cm")
        if d is None or h is None:
            return None
        return pi * (d / 2.0) ** 2 * h

    if mode == "rectangular":
        L = _num("ring_length_cm")
        W = _num("ring_width_cm")
        H = _num("ring_height_cm")
        if None in (L, W, H):
            return None
        return L * W * H  # type: ignore[operator]

    if mode == "known_volume":
        # 1 mL = 1 cm³
        return _num("known_volume_ml")

    return None