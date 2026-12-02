"""
Density (ASTM D7263-21 Method A) — calculation engine.

Pure functions. No Qt, no I/O. Takes a structured inputs dict and
returns a DensityResult. Any section can be missing from the inputs
(the UI allows partial saves) — the calc returns None for values
that couldn't be computed and populates warnings instead of raising.

Equation reference:
    ρ_wet      = (M_ring+wet - M_ring_empty) / V_ring
    ρ_d        = ρ_wet / (1 + w/100)                          (w in %)
    ρ_d,max    = (M_mold+dry - M_mold_empty) / V_mold         (D4253)
    ρ_d,min    = (M_mold+loose_dry - M_mold_empty) / V_mold   (D4254)
    ρ_d,tmax   = Gs × ρ_water                                 (water @ 20 °C)
    Dr (%)     = 100 × ρ_d,max × (ρ_d - ρ_d,min)
                     / [ρ_d × (ρ_d,max - ρ_d,min)]

Alternative ρ_wet / ρ_d source (v0.2.1): when the Moisture Content test
measured the specimen volume (so volumetric water content exists), ρ_wet
and ρ_d can be taken straight from the MC record:
    ρ_wet = M_wet / V,   ρ_d = M_dry / V                     (MC record)

Porosity from a 100 % saturated wet specimen (S = 1, all pores water):
    n = (ρ_wet − ρ_d) / ρ_water                               (water @ 20 °C)
    e = n / (1 − n)
Only computed when the user marks the wet specimen as saturated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import pi
from typing import Any

from .protocol import (
    RHO_WATER_20C,
    GEOMETRY_MODES,
    BULK_DENSITY_SANE_RANGE,
)


# -----------------------------------------------------------------------------
# Result container
# -----------------------------------------------------------------------------

@dataclass
class DensityResult:
    """Structured density outputs. Every numeric field is Optional so
    partial results render cleanly — e.g. ρ_wet present, ρ_d absent
    because MC hasn't been run yet."""
    # Wet / dry bulk
    wet_specimen_volume_cm3: float | None = None
    mass_wet_soil_g: float | None = None
    wet_bulk_density_g_cm3: float | None = None
    dry_bulk_density_g_cm3: float | None = None

    # Pull provenance — who we got w and Gs from, if anyone.
    w_used_pct: float | None = None
    w_source: str | None = None                     # e.g. "mc_record"
    gs_used: float | None = None
    gs_source: str | None = None                    # e.g. "sg_record"

    # Max / min / theoretical
    max_specimen_dry_mass_g: float | None = None
    max_dry_bulk_density_g_cm3: float | None = None
    min_specimen_dry_mass_g: float | None = None
    min_dry_bulk_density_g_cm3: float | None = None
    theoretical_max_dry_density_g_cm3: float | None = None

    # Relative density (%), only computed when all three inputs exist.
    relative_density_pct: float | None = None

    # Where ρ_wet / ρ_d came from: "ring" (measured here) | "mc_record".
    bulk_density_source: str | None = None
    # Porosity from a saturated wet specimen (S = 1).
    specimen_saturated: bool = False
    porosity: float | None = None                   # fraction 0–1
    void_ratio: float | None = None
    porosity_source: str | None = None              # "saturated_wet_dry"

    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "wet_specimen_volume_cm3": self.wet_specimen_volume_cm3,
            "mass_wet_soil_g": self.mass_wet_soil_g,
            "wet_bulk_density_g_cm3": self.wet_bulk_density_g_cm3,
            "dry_bulk_density_g_cm3": self.dry_bulk_density_g_cm3,
            "w_used_pct": self.w_used_pct,
            "w_source": self.w_source,
            "gs_used": self.gs_used,
            "gs_source": self.gs_source,
            "max_specimen_dry_mass_g": self.max_specimen_dry_mass_g,
            "max_dry_bulk_density_g_cm3": self.max_dry_bulk_density_g_cm3,
            "min_specimen_dry_mass_g": self.min_specimen_dry_mass_g,
            "min_dry_bulk_density_g_cm3": self.min_dry_bulk_density_g_cm3,
            "theoretical_max_dry_density_g_cm3":
                self.theoretical_max_dry_density_g_cm3,
            "relative_density_pct": self.relative_density_pct,
            "bulk_density_source": self.bulk_density_source,
            "specimen_saturated": self.specimen_saturated,
            "porosity": self.porosity,
            "void_ratio": self.void_ratio,
            "porosity_source": self.porosity_source,
            "warnings": list(self.warnings),
        }


# -----------------------------------------------------------------------------
# Main entry point
# -----------------------------------------------------------------------------

def compute_density(
    inputs: dict[str, Any],
    *,
    w_pct_from_mc: float | None = None,
    gs_from_sg: float | None = None,
    mc_bulk: dict[str, Any] | None = None,
) -> DensityResult:
    """Compute every density quantity the inputs support.

    `inputs` structure (all sections optional except wet_bulk):
        {
          "wet_bulk": {
            "geometry": {"mode": "cylinder"|"rectangular"|"known_volume", ...},
            "ring_mass_empty_g": float,
            "ring_plus_wet_soil_g": float,
          },
          "max_density": {                       # optional
            "mold_volume_ml": float,
            "mold_mass_empty_g": float,          # from registered equipment
            "mass_mold_plus_dry_soil_g": float,
          },
          "min_density": {                       # optional
            "mold_volume_ml": float,             # same-as-max or custom
            "mold_mass_empty_g": float,
            "mass_mold_plus_loose_soil_g": float,
          },
        }

    `w_pct_from_mc` and `gs_from_sg` are passed separately because they
    come from other test records, not the user's Density form.

    Never raises on missing sections. Non-physical values (negative
    masses, zero volumes) produce warnings and leave the affected
    results as None.

    `mc_bulk` (optional) is the MC record's measured bulk densities:
        {"wet_bulk_density_g_cm3": float, "dry_bulk_density_g_cm3": float,
         "volume_cm3": float, "gravimetric_water_content_pct": float}
    It is used when inputs["wet_bulk"]["source"] == "mc_record".
    inputs["wet_bulk"]["saturated"] = True enables the porosity calc.
    """
    result = DensityResult()

    wet_section = inputs.get("wet_bulk")
    source = (wet_section or {}).get("source", "ring") if isinstance(wet_section, dict) else "ring"
    if source == "mc_record":
        _take_wet_and_dry_from_mc(mc_bulk, result)
    else:
        _compute_wet_and_dry(wet_section, w_pct_from_mc, result)
        if result.wet_bulk_density_g_cm3 is not None:
            result.bulk_density_source = "ring"
    if isinstance(wet_section, dict) and wet_section.get("saturated"):
        result.specimen_saturated = True
        _compute_saturated_porosity(result)
    _compute_max_density(inputs.get("max_density"), result)
    _compute_min_density(inputs.get("min_density"), result)
    _compute_theoretical_max(gs_from_sg, result)
    _compute_relative_density(result)
    _check_sanity(result)

    return result


# -----------------------------------------------------------------------------
# Sub-calcs
# -----------------------------------------------------------------------------

def _compute_wet_and_dry(
    wet_section: dict[str, Any] | None,
    w_pct: float | None,
    result: DensityResult,
) -> None:
    """ρ_wet from ring geometry + masses, ρ_d from ρ_wet and w."""
    if not isinstance(wet_section, dict):
        # No wet-bulk section at all — most partial case. Not an error.
        return

    geom = wet_section.get("geometry")
    volume_cm3 = compute_ring_volume(geom) if isinstance(geom, dict) else None
    if volume_cm3 is None or volume_cm3 <= 0:
        if geom is not None:
            result.warnings.append(
                "Specimen ring geometry is missing or produces zero volume."
            )
        return
    result.wet_specimen_volume_cm3 = volume_cm3

    m_empty = _num(wet_section.get("ring_mass_empty_g"))
    m_plus_wet = _num(wet_section.get("ring_plus_wet_soil_g"))
    if m_empty is None or m_plus_wet is None:
        return
    if m_plus_wet <= m_empty:
        result.warnings.append(
            "Ring + wet soil mass is not greater than the empty ring mass."
        )
        return

    m_wet = m_plus_wet - m_empty
    result.mass_wet_soil_g = m_wet
    result.wet_bulk_density_g_cm3 = m_wet / volume_cm3

    # ρ_d from w — only if w was supplied by MC.
    if w_pct is not None:
        w = float(w_pct)
        if w < 0:
            result.warnings.append(
                "Gravimetric water content from MC is negative — ignored."
            )
            return
        result.w_used_pct = w
        result.w_source = "mc_record"
        result.dry_bulk_density_g_cm3 = \
            result.wet_bulk_density_g_cm3 / (1.0 + w / 100.0)


def _take_wet_and_dry_from_mc(
    mc_bulk: dict[str, Any] | None,
    result: DensityResult,
) -> None:
    """ρ_wet and ρ_d straight from the MC record (MC measured the volume)."""
    if not isinstance(mc_bulk, dict):
        result.warnings.append(
            "Wet density source is the MC record, but MC has no measured "
            "specimen volume (volumetric water content) for this sample."
        )
        return
    rho_wet = _num(mc_bulk.get("wet_bulk_density_g_cm3"))
    rho_d = _num(mc_bulk.get("dry_bulk_density_g_cm3"))
    if rho_wet is None or rho_d is None or rho_wet <= 0 or rho_d <= 0:
        result.warnings.append(
            "MC record is missing ρ_wet / ρ_d — enter the specimen "
            "geometry in the MC test, or measure ρ_wet here with a ring."
        )
        return
    result.bulk_density_source = "mc_record"
    result.wet_specimen_volume_cm3 = _num(mc_bulk.get("volume_cm3"))
    result.wet_bulk_density_g_cm3 = rho_wet
    result.dry_bulk_density_g_cm3 = rho_d
    w = _num(mc_bulk.get("gravimetric_water_content_pct"))
    if w is not None:
        result.w_used_pct = w
        result.w_source = "mc_record"


def _compute_saturated_porosity(result: DensityResult) -> None:
    """n = (ρ_wet − ρ_d)/ρ_water for a 100 % saturated specimen."""
    rho_wet = result.wet_bulk_density_g_cm3
    rho_d = result.dry_bulk_density_g_cm3
    if rho_wet is None or rho_d is None:
        result.warnings.append(
            "Specimen marked 100 % saturated, but porosity needs both "
            "ρ_wet and ρ_d (ρ_d needs MC)."
        )
        return
    n = (rho_wet - rho_d) / RHO_WATER_20C
    if not 0.0 < n < 1.0:
        result.warnings.append(
            f"Saturated porosity n = {n:.3f} is outside 0–1 — check ρ_wet, "
            "ρ_d and whether the specimen was really saturated."
        )
        return
    result.porosity = n
    result.void_ratio = n / (1.0 - n)
    result.porosity_source = "saturated_wet_dry"


def _compute_max_density(
    section: dict[str, Any] | None,
    result: DensityResult,
) -> None:
    if not isinstance(section, dict):
        return
    # Accept cm³ (current key) or ml (legacy key from records saved
    # before the rename). They're numerically identical: 1 mL = 1 cm³.
    V = _num(section.get("mold_volume_cm3"))
    if V is None:
        V = _num(section.get("mold_volume_ml"))
    m_empty = _num(section.get("mold_mass_empty_g"))
    m_plus = _num(section.get("mass_mold_plus_dry_soil_g"))
    if V is None or m_empty is None or m_plus is None:
        return
    if V <= 0:
        result.warnings.append("Max-density mold volume is not positive.")
        return
    if m_plus <= m_empty:
        result.warnings.append(
            "Max-density: mold + dry soil mass is not greater than "
            "empty mold mass."
        )
        return
    m_s = m_plus - m_empty
    result.max_specimen_dry_mass_g = m_s
    result.max_dry_bulk_density_g_cm3 = m_s / V


def _compute_min_density(
    section: dict[str, Any] | None,
    result: DensityResult,
) -> None:
    """Identical equation to max; separate section so provenance of
    the mold (same-as-max vs custom) can differ in the record."""
    if not isinstance(section, dict):
        return
    # Accept cm³ (current key) or ml (legacy key).
    V = _num(section.get("mold_volume_cm3"))
    if V is None:
        V = _num(section.get("mold_volume_ml"))
    m_empty = _num(section.get("mold_mass_empty_g"))
    m_plus = _num(section.get("mass_mold_plus_loose_soil_g"))
    if V is None or m_empty is None or m_plus is None:
        return
    if V <= 0:
        result.warnings.append("Min-density mold volume is not positive.")
        return
    if m_plus <= m_empty:
        result.warnings.append(
            "Min-density: mold + loose soil mass is not greater than "
            "empty mold mass."
        )
        return
    m_s = m_plus - m_empty
    result.min_specimen_dry_mass_g = m_s
    result.min_dry_bulk_density_g_cm3 = m_s / V


def _compute_theoretical_max(
    gs: float | None, result: DensityResult,
) -> None:
    if gs is None:
        return
    if gs <= 0:
        result.warnings.append(
            "Specific gravity from SG record is not positive — ignored."
        )
        return
    result.gs_used = float(gs)
    result.gs_source = "sg_record"
    result.theoretical_max_dry_density_g_cm3 = gs * RHO_WATER_20C


def _compute_relative_density(result: DensityResult) -> None:
    """Dr (%) requires ρ_d, ρ_d,min, ρ_d,max — all three or nothing.

        Dr = 100 × [ρ_d,max × (ρ_d − ρ_d,min)]
                 / [ρ_d     × (ρ_d,max − ρ_d,min)]
    """
    rd = result.dry_bulk_density_g_cm3
    rd_min = result.min_dry_bulk_density_g_cm3
    rd_max = result.max_dry_bulk_density_g_cm3
    if rd is None or rd_min is None or rd_max is None:
        return
    if rd_max == rd_min:
        result.warnings.append(
            "Relative density undefined: ρ_d,max equals ρ_d,min."
        )
        return
    if rd == 0:
        result.warnings.append(
            "Relative density undefined: ρ_d is zero."
        )
        return
    dr = 100.0 * rd_max * (rd - rd_min) / (rd * (rd_max - rd_min))
    result.relative_density_pct = dr
    if dr < 0 or dr > 100:
        result.warnings.append(
            f"Relative density = {dr:.1f} % is outside the expected 0–100 "
            "range; check that ρ_d,min ≤ ρ_d ≤ ρ_d,max."
        )


def _check_sanity(result: DensityResult) -> None:
    """Flag bulk densities outside physically plausible range."""
    lo, hi = BULK_DENSITY_SANE_RANGE
    for label, val in (
        ("ρ_wet", result.wet_bulk_density_g_cm3),
        ("ρ_d", result.dry_bulk_density_g_cm3),
        ("ρ_d,max", result.max_dry_bulk_density_g_cm3),
        ("ρ_d,min", result.min_dry_bulk_density_g_cm3),
    ):
        if val is None:
            continue
        if val < lo or val > hi:
            result.warnings.append(
                f"{label} = {val:.3f} g/cm³ is outside the plausible "
                f"range {lo}–{hi} g/cm³. Re-check the inputs."
            )

    # Physical ordering: ρ_d,min ≤ ρ_d ≤ ρ_d,max. We've already caught
    # exact equality in _compute_relative_density; here we catch order
    # violations that didn't block the Dr calc.
    rd = result.dry_bulk_density_g_cm3
    if rd is not None and result.max_dry_bulk_density_g_cm3 is not None:
        if rd > result.max_dry_bulk_density_g_cm3:
            result.warnings.append(
                "ρ_d > ρ_d,max — the specimen appears denser than the "
                "vibratory maximum. Check for data-entry errors."
            )
    if rd is not None and result.min_dry_bulk_density_g_cm3 is not None:
        if rd < result.min_dry_bulk_density_g_cm3:
            result.warnings.append(
                "ρ_d < ρ_d,min — the specimen appears looser than the "
                "vibratory minimum. Check for data-entry errors."
            )
    tmax = result.theoretical_max_dry_density_g_cm3
    if rd is not None and tmax is not None and rd > tmax:
        result.warnings.append(
            f"ρ_d = {rd:.3f} > ρ_d,tmax = {tmax:.3f} g/cm³. ρ_d cannot "
            "physically exceed the theoretical max (zero air voids). "
            "Check the moisture content or specific gravity input."
        )


# -----------------------------------------------------------------------------
# Geometry
# -----------------------------------------------------------------------------

def compute_ring_volume(geometry: dict[str, Any]) -> float | None:
    """Volume of a specimen ring in cm³. Mirrors MC's _compute_volume
    but exposed publicly here because Density uses it from its UI
    preview too (not just the calc engine)."""
    mode = geometry.get("mode")

    def _pos(key: str) -> float | None:
        v = _num(geometry.get(key))
        return v if (v is not None and v > 0) else None

    if mode == "cylinder":
        d = _pos("ring_inner_diameter_cm")
        h = _pos("ring_height_cm")
        if d is None or h is None:
            return None
        return pi * (d / 2.0) ** 2 * h

    if mode == "rectangular":
        L = _pos("ring_length_cm")
        W = _pos("ring_width_cm")
        H = _pos("ring_height_cm")
        if None in (L, W, H):
            return None
        return L * W * H  # type: ignore[operator]

    if mode == "known_volume":
        # 1 mL = 1 cm³
        return _pos("known_volume_ml")

    return None


# -----------------------------------------------------------------------------
# Internal helpers
# -----------------------------------------------------------------------------

def _num(v: Any) -> float | None:
    """Parse a dict value into a float, or None on failure / missing."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None