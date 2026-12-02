"""
Sieve Analysis (ASTM D422) — calculation engine.

Pure functions. No Qt, no I/O.

inputs dict (passed to compute_sieve):
    {
        "Md_g": float,
        "material_source": "washed_hydrometer" | "separate_portion" | "standalone",
        "sieves": [{"opening_mm": float, "mass_retained_g": float}, ...],
        "pan_g": float,
        "notes": str,
    }

hydro_readings (optional list from hydrometer record):
    [{"Dm_mm": float, "Nm_pct": float}, ...]
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .protocol import (
    NO200_MM, SOURCE_WASHED_HYDRO,
    DECIMALS_MASS, DECIMALS_PCT, DECIMALS_D, DECIMALS_COEFF,
)


@dataclass
class SieveRow:
    opening_mm: float
    mass_retained_g: float
    cum_retained_g: float
    pct_retained: float
    cum_pct_retained: float
    pct_passing: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "opening_mm":       self.opening_mm,
            "mass_retained_g":  self.mass_retained_g,
            "cum_retained_g":   self.cum_retained_g,
            "pct_retained":     self.pct_retained,
            "cum_pct_retained": self.cum_pct_retained,
            "pct_passing":      self.pct_passing,
        }


@dataclass
class SieveResult:
    Md_g: float
    rows: list[SieveRow]           # sorted coarse → fine
    pan_g: float
    total_recovered_g: float
    recovery_pct: float
    D10: float | None
    D30: float | None
    D60: float | None
    Cu: float | None
    Cc: float | None
    combined_Ds: list[float] | None   # sieve + scaled hydrometer diameters
    combined_Ns: list[float] | None   # sieve + scaled hydrometer % finer

    def to_dict(self) -> dict[str, Any]:
        return {
            "Md_g":              self.Md_g,
            "rows":              [r.to_dict() for r in self.rows],
            "pan_g":             self.pan_g,
            "total_recovered_g": self.total_recovered_g,
            "recovery_pct":      self.recovery_pct,
            "D10":               self.D10,
            "D30":               self.D30,
            "D60":               self.D60,
            "Cu":                self.Cu,
            "Cc":                self.Cc,
            "combined_Ds":       self.combined_Ds,
            "combined_Ns":       self.combined_Ns,
        }


# ---------------------------------------------------------------------------
# Log-linear interpolation
# ---------------------------------------------------------------------------

def _interpolate_D_at_pct(
    openings_mm: list[float],
    pct_passing: list[float],
    target_pct: float,
) -> float | None:
    """Find diameter at a given % passing via log-linear interpolation.

    Inputs need not be sorted; function sorts internally.
    Returns None if target is outside the data range.
    """
    if len(openings_mm) < 2:
        return None
    pairs = sorted(zip(openings_mm, pct_passing))
    Ds = [p[0] for p in pairs]
    Ns = [p[1] for p in pairs]
    if target_pct < Ns[0] or target_pct > Ns[-1]:
        return None
    for i in range(len(Ds) - 1):
        if Ns[i] <= target_pct <= Ns[i + 1]:
            D_lo, D_hi = Ds[i], Ds[i + 1]
            N_lo, N_hi = Ns[i], Ns[i + 1]
            if D_lo <= 0 or D_hi <= 0 or N_hi == N_lo:
                return None
            t = (target_pct - N_lo) / (N_hi - N_lo)
            return round(math.exp(math.log(D_lo) + t * (math.log(D_hi) - math.log(D_lo))),
                         DECIMALS_D)
    return None


def _interpolate_pct_at_D(
    openings_mm: list[float],
    pct_passing: list[float],
    target_D: float,
) -> float | None:
    """Find % passing at a given diameter via log-linear interpolation."""
    if len(openings_mm) < 2 or target_D <= 0:
        return None
    pairs = sorted(zip(openings_mm, pct_passing))
    Ds = [p[0] for p in pairs]
    Ns = [p[1] for p in pairs]
    if target_D < Ds[0] or target_D > Ds[-1]:
        return None
    for i in range(len(Ds) - 1):
        if Ds[i] <= target_D <= Ds[i + 1]:
            D_lo, D_hi = Ds[i], Ds[i + 1]
            N_lo, N_hi = Ns[i], Ns[i + 1]
            if D_lo <= 0 or D_hi <= 0 or D_lo == D_hi:
                return None
            t = (math.log(target_D) - math.log(D_lo)) / (math.log(D_hi) - math.log(D_lo))
            return N_lo + t * (N_hi - N_lo)
    return None


# ---------------------------------------------------------------------------
# Hydrometer scaling helper
# ---------------------------------------------------------------------------

def _scale_hydro_to_sieve(
    hydro_readings: list[dict[str, Any]],
    pct_passing_no200: float | None,
    material_source: str,
) -> tuple[list[float], list[float]]:
    """Return (Dm_mm list, scaled Nm_pct list) ready to append to a combined PSD.

    For SOURCE_WASHED_HYDRO the hydrometer readings are used as-is (the
    specimen was already washed so the % finer values refer to the same mass).
    For other sources the hydrometer Nm values are scaled down by the
    % passing No. 200 from the sieve analysis (ASTM D422 §10.2).
    """
    scale = 1.0
    if material_source != SOURCE_WASHED_HYDRO and pct_passing_no200 is not None:
        scale = pct_passing_no200 / 100.0
    hDs = [float(r["Dm_mm"]) for r in hydro_readings if r.get("Dm_mm") is not None]
    hNs = [float(r["Nm_pct"]) * scale for r in hydro_readings if r.get("Nm_pct") is not None]
    return hDs, hNs


# ---------------------------------------------------------------------------
# Main computation
# ---------------------------------------------------------------------------

def compute_sieve(
    inputs: dict[str, Any],
    hydro_readings: list[dict[str, Any]] | None = None,
) -> SieveResult:
    """Compute sieve analysis per ASTM D422. Raises ValueError on bad inputs."""
    Md = float(inputs["Md_g"])
    if Md <= 0:
        raise ValueError("Dry mass (Md_g) must be > 0.")

    sieve_inputs = inputs.get("sieves") or []
    if not sieve_inputs:
        raise ValueError("At least one sieve with a retained mass is required.")

    pan_g = float(inputs.get("pan_g") or 0.0)
    material_source: str = inputs.get("material_source", "standalone")

    sorted_sieves = sorted(sieve_inputs, key=lambda s: float(s["opening_mm"]), reverse=True)

    rows: list[SieveRow] = []
    cum_retained = 0.0
    for s in sorted_sieves:
        opening = float(s["opening_mm"])
        retained = float(s["mass_retained_g"])
        cum_retained += retained
        rows.append(SieveRow(
            opening_mm=opening,
            mass_retained_g=round(retained, DECIMALS_MASS),
            cum_retained_g=round(cum_retained, DECIMALS_MASS),
            pct_retained=round(retained / Md * 100, DECIMALS_PCT),
            cum_pct_retained=round(cum_retained / Md * 100, DECIMALS_PCT),
            pct_passing=round(max(0.0, 100.0 - cum_retained / Md * 100), DECIMALS_PCT),
        ))

    total_recovered = cum_retained + pan_g
    recovery_pct = round(total_recovered / Md * 100, DECIMALS_PCT)

    openings = [r.opening_mm for r in rows]
    passings = [r.pct_passing for r in rows]

    D60 = _interpolate_D_at_pct(openings, passings, 60.0)
    D30 = _interpolate_D_at_pct(openings, passings, 30.0)
    D10 = _interpolate_D_at_pct(openings, passings, 10.0)

    Cu: float | None = None
    Cc: float | None = None
    if D60 is not None and D10 is not None and D10 > 0:
        Cu = round(D60 / D10, DECIMALS_COEFF)
    if D30 is not None and D60 is not None and D10 is not None and D10 > 0 and D60 > 0:
        Cc = round(D30 ** 2 / (D60 * D10), DECIMALS_COEFF)

    # Combined PSD
    combined_Ds: list[float] | None = None
    combined_Ns: list[float] | None = None
    if hydro_readings:
        pct_pass_no200 = _interpolate_pct_at_D(openings, passings, NO200_MM)
        scale = 1.0
        if material_source != SOURCE_WASHED_HYDRO and pct_pass_no200 is not None:
            scale = pct_pass_no200 / 100.0

        hydro_Ds = [float(r["Dm_mm"]) for r in hydro_readings if r.get("Dm_mm") is not None]
        hydro_Ns = [float(r["Nm_pct"]) * scale for r in hydro_readings if r.get("Nm_pct") is not None]

        sieve_Ds = [r.opening_mm for r in rows]
        sieve_Ns = [r.pct_passing for r in rows]

        combined_Ds = sieve_Ds + hydro_Ds
        combined_Ns = sieve_Ns + hydro_Ns

    return SieveResult(
        Md_g=round(Md, DECIMALS_MASS),
        rows=rows,
        pan_g=round(pan_g, DECIMALS_MASS),
        total_recovered_g=round(total_recovered, DECIMALS_MASS),
        recovery_pct=recovery_pct,
        D10=D10, D30=D30, D60=D60,
        Cu=Cu, Cc=Cc,
        combined_Ds=combined_Ds,
        combined_Ns=combined_Ns,
    )
