"""
Hydrometer analysis (ASTM D7928-17) — calculation engine.

Pure functions. No Qt, no I/O.

All equation numbers refer to ASTM D7928-17. Constants are hard-coded
from the lab procedure specification — do not infer or change without spec update.

Inputs structure (passed to compute_hydrometer):
    inputs = {
        "Md_g": float,              # dry mass of sample (g)
        "Md_method": str,           # "wc_companion" or "manual"
        "Gs": float,                # specific gravity of solids
        "Gs_source": str,           # "sg_record" or "manual"
        "readings": [
            {
                "time_min": float,       # elapsed time (min)
                "temperature_c": float,  # suspension temperature (°C)
                "r_reading": float,      # raw hydrometer reading
            },
            ...
        ],
        "notes": str,
    }

hydrometer_params (from equipment registry):
    {
        "type": "151H" | "152H",
        "Vhb_cm3": float,      # bulb volume (cm³)
        "Hr1_cm": float,       # effective depth at scale reading r1 (cm)
        "Hr2_cm": float,       # effective depth at scale reading r2 (cm)
        "Cm": float,           # meniscus correction (same units as reading)
        "A_constant": float,   # 151H calibration constant (required if type=151H)
        "B_constant": float,   # 152H calibration constant (required if type=152H)
    }

sed_cylinder_params (from equipment registry):
    {
        "Ac_cm2": float,   # cross-sectional area (cm²)
    }
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .protocol import (
    VSP_CM3, MU_G_CM_S, RHO_W_G_CM3, G_CM_S2, RHO_C_G_CM3,
    R1_151H, R2_151H, R1_152H, R2_152H,
    DECIMALS_D, DECIMALS_N,
    USDA_CLAY_MAX_MM, USDA_SILT_MAX_MM,
)


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------

@dataclass
class HydrometerReadingResult:
    """Computed outputs for a single hydrometer reading."""
    time_min: float
    temperature_c: float
    r_reading: float
    rd_m: float      # zero-reading correction at Tm (Eq 6 or 7)
    Nm_pct: float    # percent finer (Eq 8 or 9)
    Hm_cm: float     # effective depth in cm (Eq 10)
    Dm_mm: float     # particle diameter in mm (Eq 11)

    def to_dict(self) -> dict[str, Any]:
        return {
            "time_min": self.time_min,
            "temperature_c": self.temperature_c,
            "r_reading": self.r_reading,
            "rd_m": self.rd_m,
            "Nm_pct": self.Nm_pct,
            "Hm_cm": self.Hm_cm,
            "Dm_mm": self.Dm_mm,
        }


@dataclass
class HydrometerResult:
    """Full hydrometer analysis results for one sample session."""
    hydrometer_type: str              # "151H" or "152H"
    Md_g: float                       # dry mass used
    Gs: float                         # specific gravity used
    readings: list[HydrometerReadingResult]
    pct_clay: float | None            # % finer at 0.002 mm (interpolated)
    pct_silt: float | None            # % between 0.002 and 0.050 mm
    pct_sand: float | None            # % coarser than 0.050 mm (in hydrometer range)
    usda_class: str | None            # USDA texture triangle classification

    def to_dict(self) -> dict[str, Any]:
        return {
            "hydrometer_type": self.hydrometer_type,
            "Md_g": self.Md_g,
            "Gs": self.Gs,
            "readings": [r.to_dict() for r in self.readings],
            "pct_clay": self.pct_clay,
            "pct_silt": self.pct_silt,
            "pct_sand": self.pct_sand,
            "usda_class": self.usda_class,
        }


# ---------------------------------------------------------------------------
# Equation implementations (ASTM D7928-17)
# ---------------------------------------------------------------------------

def _rd_m_151h(A: float, Tm: float) -> float:
    """Eq (6) — 151H temperature-corrected zero reading."""
    return A - 7.784e-6 * Tm - 4.959e-6 * Tm ** 2


def _rd_m_152h(B: float, Tm: float) -> float:
    """Eq (7) — 152H temperature-corrected zero reading."""
    return B - 1.248e-2 * Tm - 7.950e-3 * Tm ** 2


def _nm_151h(Gs: float, Md: float, rho_c: float, rm: float, rd_m: float) -> float:
    """Eq (8) — 151H percent finer. rm is raw hydrometer reading."""
    return (Gs / (Gs - 1)) * (VSP_CM3 / Md) * rho_c * (rm - rd_m) * 100


def _nm_152h(Gs: float, Md: float, rm: float, rd_m: float) -> float:
    """Eq (9) — 152H percent finer. rm is raw hydrometer reading (g/L)."""
    return 0.6226 * (Gs / (Gs - 1)) * (VSP_CM3 / Md) * (rm - rd_m) * (100 / 1000)


def _hm(
    Hr1: float, Hr2: float, r1: float, r2: float,
    rm: float, Cm: float, Vhb: float, Ac: float,
) -> float:
    """Eq (10) — effective depth in cm. rm is raw reading; Cm corrects for meniscus."""
    return Hr2 + ((Hr1 - Hr2) / (r2 - r1)) * (r2 - rm + Cm) - (Vhb / (2.0 * Ac))


def _dm(Gs: float, Hm: float, tm_min: float) -> float:
    """Eq (11) — particle diameter in mm.

    Uses constants MU, RHO_W, G from protocol (at 20 °C calibration conditions).
    tm_min is converted to seconds internally.
    """
    tm_s = tm_min * 60.0
    return math.sqrt(18.0 * MU_G_CM_S / (RHO_W_G_CM3 * G_CM_S2 * (Gs - 1.0)) * Hm / tm_s) * 10.0


# ---------------------------------------------------------------------------
# USDA texture triangle classification
# ---------------------------------------------------------------------------

def _interpolate_pct(Ds: list[float], Ns: list[float], target_D: float) -> float | None:
    """Log-linear interpolation of % finer at a target particle diameter.

    Ds and Ns must be paired. Returns None if fewer than 2 points or
    if target_D is outside the range on either side.
    """
    if len(Ds) < 2:
        return None
    pairs = sorted(zip(Ds, Ns))
    Ds_asc = [p[0] for p in pairs]
    Ns_asc = [p[1] for p in pairs]

    if target_D < Ds_asc[0]:
        return None
    if target_D > Ds_asc[-1]:
        return None

    for i in range(len(Ds_asc) - 1):
        D_lo, D_hi = Ds_asc[i], Ds_asc[i + 1]
        N_lo, N_hi = Ns_asc[i], Ns_asc[i + 1]
        if D_lo <= target_D <= D_hi:
            if D_lo <= 0 or D_hi <= 0 or target_D <= 0:
                return None
            t = (math.log(target_D) - math.log(D_lo)) / (math.log(D_hi) - math.log(D_lo))
            return N_lo + t * (N_hi - N_lo)
    return None


def usda_classify(pct_clay: float | None, pct_silt: float | None, pct_sand: float | None) -> str | None:
    """USDA Soil Survey Manual texture triangle classification.

    Returns None if any input is None.
    Boundaries sourced from USDA-NRCS Soil Survey Manual (1993).
    """
    if any(v is None for v in (pct_clay, pct_silt, pct_sand)):
        return None
    c, si, sa = pct_clay, pct_silt, pct_sand  # type: ignore[assignment]

    # Check high-clay classes first (most restrictive)
    if c >= 40:
        if si >= 40:
            return "Silty Clay"
        return "Clay"
    if c >= 35 and sa >= 45:
        return "Sandy Clay"
    if c >= 27:
        if si >= 40:
            return "Silty Clay Loam"
        return "Clay Loam"
    if c >= 20 and sa >= 45 and si < 28:
        return "Sandy Clay Loam"
    # Silt and Silt Loam
    if si >= 80:
        if c < 12:
            return "Silt"
        return "Silt Loam"
    if si >= 50:
        return "Silt Loam"
    if c >= 7 and si >= 28 and sa < 52:
        return "Loam"
    if sa >= 85 and si + 1.5 * c <= 15:
        return "Sand"
    if sa >= 70 and si + 2.0 * c <= 30:
        return "Loamy Sand"
    return "Sandy Loam"


# ---------------------------------------------------------------------------
# Main computation
# ---------------------------------------------------------------------------

def compute_hydrometer(
    inputs: dict[str, Any],
    hydrometer_params: dict[str, Any],
    sed_cylinder_params: dict[str, Any],
) -> HydrometerResult:
    """Compute full hydrometer analysis per ASTM D7928-17.

    Raises ValueError if readings list is missing or empty, or if
    hydrometer type is not '151H' or '152H'.
    """
    readings_in = inputs.get("readings") or []
    if not readings_in:
        raise ValueError("At least one hydrometer reading is required.")

    Md = float(inputs["Md_g"])
    Gs = float(inputs["Gs"])

    h_type: str = hydrometer_params["type"]
    Vhb = float(hydrometer_params["Vhb_cm3"])
    Hr1 = float(hydrometer_params["Hr1_cm"])
    Hr2 = float(hydrometer_params["Hr2_cm"])
    Cm = float(hydrometer_params["Cm"])
    Ac = float(sed_cylinder_params["Ac_cm2"])

    if Ac <= 0:
        raise ValueError(
            f"Sedimentation cylinder cross-section Ac = {Ac} cm² must be > 0.\n\n"
            "Edit the cylinder in the equipment registry and enter its cross-sectional area\n"
            "(standard ASTM 1000 mL cylinder: Ø63.5 mm → Ac ≈ 31.67 cm²)."
        )

    if h_type == "151H":
        calib_const = float(hydrometer_params["A_constant"])
        r1, r2 = R1_151H, R2_151H
    elif h_type == "152H":
        calib_const = float(hydrometer_params["B_constant"])
        r1, r2 = R1_152H, R2_152H
    else:
        raise ValueError(f"Unknown hydrometer type {h_type!r}. Must be '151H' or '152H'.")

    computed: list[HydrometerReadingResult] = []
    for raw in readings_in:
        tm = float(raw["time_min"])
        Tm = float(raw["temperature_c"])
        rm = float(raw["r_reading"])

        if h_type == "151H":
            rd_m = _rd_m_151h(calib_const, Tm)
            Nm = _nm_151h(Gs, Md, RHO_C_G_CM3, rm, rd_m)
        else:
            rd_m = _rd_m_152h(calib_const, Tm)
            Nm = _nm_152h(Gs, Md, rm, rd_m)

        Hm = _hm(Hr1, Hr2, r1, r2, rm, Cm, Vhb, Ac)
        if Hm <= 0:
            raise ValueError(
                f"Effective depth Hm = {Hm:.4f} cm ≤ 0 at t={tm} min "
                f"(reading rm={rm}).\n\n"
                f"Check that the hydrometer type ({h_type}) matches the "
                f"units of your readings:\n"
                f"  151H → readings are specific gravity (e.g. 1.015–1.045)\n"
                f"  152H → readings are g/L (e.g. 15–45)"
            )
        Dm = _dm(Gs, Hm, tm)

        computed.append(HydrometerReadingResult(
            time_min=tm,
            temperature_c=Tm,
            r_reading=rm,
            rd_m=round(rd_m, 5),
            Nm_pct=round(Nm, DECIMALS_N),
            Hm_cm=round(Hm, 3),
            Dm_mm=round(Dm, DECIMALS_D),
        ))

    # Sort by ascending time for correct interpolation
    computed.sort(key=lambda r: r.time_min)

    # USDA classification via log-linear interpolation
    # D is sorted ascending (small D at long times), N is ascending
    Ds = [r.Dm_mm for r in computed]
    Ns = [r.Nm_pct for r in computed]

    pct_at_clay = _interpolate_pct(Ds, Ns, USDA_CLAY_MAX_MM)
    pct_at_silt = _interpolate_pct(Ds, Ns, USDA_SILT_MAX_MM)

    if pct_at_clay is not None:
        pct_clay: float | None = round(pct_at_clay, DECIMALS_N)
    else:
        pct_clay = None

    if pct_at_silt is not None and pct_at_clay is not None:
        pct_silt: float | None = round(pct_at_silt - pct_at_clay, DECIMALS_N)
        pct_sand: float | None = round(100.0 - pct_at_silt, DECIMALS_N)
    else:
        pct_silt = None
        pct_sand = None

    usda = usda_classify(pct_clay, pct_silt, pct_sand)

    return HydrometerResult(
        hydrometer_type=h_type,
        Md_g=Md,
        Gs=Gs,
        readings=computed,
        pct_clay=pct_clay,
        pct_silt=pct_silt,
        pct_sand=pct_sand,
        usda_class=usda,
    )
