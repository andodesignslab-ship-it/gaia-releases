"""
Laser PSA — pure calculations (no Qt, no I/O).

Workflow:
  1. parse_csv(text)              → Distribution
  2. average_distributions([...]) → Distribution  (multi-run averaging)
  3. calc_laser_psa(inputs, rho_d, gs) → LaserPSACalcResult
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .protocol import (
    CSV_HEADER_LINES, PERCENTILES,
    CLAY_UPPER_UM, SILT_UPPER_UM,
    KC_RHO_W, KC_G, KC_MU,
    HAZEN_C_H, TERZAGHI_C_S,
)

# [(diameter_lower_µm, differential_volume_pct), ...]
Distribution = list[tuple[float, float]]


@dataclass
class LaserPSACalcResult:
    channels: Distribution                    # averaged distribution used for calc
    cumulative: list[tuple[float, float]]     # [(diam_µm, cum_vol_pct), ...]
    d_values: dict[int, float | None]         # {3: None, 10: 12.3, 50: 45.6, ...}
    cu: float | None                          # D60 / D10
    cc: float | None                          # D30² / (D10 × D60)
    sorting: float | None                     # (D84 − D16) / 2  µm
    pct_clay: float                           # cumulative at CLAY_UPPER_UM
    pct_silt: float                           # cum at SILT_UPPER_UM − pct_clay
    pct_sand: float                           # 100 − pct_clay − pct_silt
    porosity: float | None                    # 1 − ρ_d / (Gs × ρ_w)
    void_ratio: float | None                  # n / (1 − n)
    k_kozeny_carman_cm_s: float | None
    k_hazen_m_s: float | None
    k_terzaghi_cm_s: float | None
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------

def parse_csv(text: str) -> Distribution:
    """
    Parse one instrument CSV export.
    Skips the first CSV_HEADER_LINES lines, then reads two columns:
      diameter_lower_µm, diff_volume_pct
    Rows with empty or missing volume are treated as 0.0.
    Rows with non-positive diameter are skipped.
    """
    lines = text.splitlines()
    result: Distribution = []
    for line in lines[CSV_HEADER_LINES:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split(",")
        if len(parts) < 1:
            continue
        try:
            diam = float(parts[0])
        except ValueError:
            continue
        if diam <= 0:
            continue
        try:
            vol = float(parts[1].strip()) if len(parts) > 1 and parts[1].strip() else 0.0
        except ValueError:
            vol = 0.0
        result.append((diam, max(0.0, vol)))
    return result


# ---------------------------------------------------------------------------
# Multi-run averaging
# ---------------------------------------------------------------------------

def average_distributions(dists: list[Distribution]) -> Distribution:
    """
    Average N same-channel distributions channel-by-channel.
    Result is renormalized so differential volumes sum to 100.
    Raises ValueError if channel counts differ.
    """
    if not dists:
        raise ValueError("No distributions provided.")
    if len(dists) == 1:
        return list(dists[0])

    ref_len = len(dists[0])
    if not all(len(d) == ref_len for d in dists):
        raise ValueError(
            f"CSV files have different channel counts "
            f"({', '.join(str(len(d)) for d in dists)}) — cannot average."
        )

    n = len(dists)
    averaged: Distribution = []
    for i in range(ref_len):
        diam = dists[0][i][0]
        avg_vol = sum(d[i][1] for d in dists) / n
        averaged.append((diam, avg_vol))

    total = sum(v for _, v in averaged)
    if total > 0:
        averaged = [(d, v / total * 100.0) for d, v in averaged]
    return averaged


# ---------------------------------------------------------------------------
# Cumulative distribution
# ---------------------------------------------------------------------------

def _build_cumulative(dist: Distribution) -> list[tuple[float, float]]:
    """
    Cumulative[i] = (diam[i], sum of diff_vol[0 .. i-1]).
    First point is always (diam[0], 0.0).
    A closing sentinel at the last diameter carries the full sum (~100%).
    """
    cumulative: list[tuple[float, float]] = []
    running = 0.0
    for diam, vol in dist:
        cumulative.append((diam, running))
        running += vol
    if dist:
        cumulative.append((dist[-1][0] * 1.001, running))
    return cumulative


# ---------------------------------------------------------------------------
# Interpolation helpers
# ---------------------------------------------------------------------------

def _interp_percentile(cumulative: list[tuple[float, float]], p: float) -> float | None:
    """Diameter at which cumulative volume equals p%. Linear interpolation."""
    if not cumulative or p <= cumulative[0][1] or p >= cumulative[-1][1]:
        return None
    for i in range(1, len(cumulative)):
        d0, c0 = cumulative[i - 1]
        d1, c1 = cumulative[i]
        if c0 <= p <= c1:
            if c1 == c0:
                return d0
            return d0 + (p - c0) / (c1 - c0) * (d1 - d0)
    return None


def _interp_cumulative_at(cumulative: list[tuple[float, float]], diam: float) -> float:
    """Cumulative % at a given diameter. Clamps to [0, last_cum]."""
    if not cumulative:
        return 0.0
    if diam <= cumulative[0][0]:
        return 0.0
    if diam >= cumulative[-1][0]:
        return cumulative[-1][1]
    for i in range(1, len(cumulative)):
        d0, c0 = cumulative[i - 1]
        d1, c1 = cumulative[i]
        if d0 <= diam <= d1:
            if d1 == d0:
                return c0
            return c0 + (diam - d0) / (d1 - d0) * (c1 - c0)
    return cumulative[-1][1]


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def calc_laser_psa(
    inputs: dict[str, Any],
    rho_d: float | None = None,   # dry bulk density g/cm³ (from Density test)
    gs: float | None = None,       # specific gravity (from SG test)
) -> LaserPSACalcResult:
    """
    Full laser PSA calculation.

    inputs must contain:
      "files": [{"filename": str, "content": str}, ...]
    """
    warnings: list[str] = []

    # ---- 1. Parse -------------------------------------------------------
    dists: list[Distribution] = []
    for f in (inputs.get("files") or []):
        try:
            d = parse_csv(f.get("content", ""))
            if d:
                dists.append(d)
            else:
                warnings.append(f"No data rows found in {f.get('filename', '?')}.")
        except Exception as exc:
            warnings.append(f"Parse error in {f.get('filename', '?')}: {exc}")

    if not dists:
        raise ValueError("No valid CSV data to process.")

    # ---- 2. Average -----------------------------------------------------
    try:
        averaged = average_distributions(dists)
    except ValueError as exc:
        warnings.append(f"{exc}  Using first file only.")
        averaged = list(dists[0])

    # ---- 3. Cumulative --------------------------------------------------
    cumulative = _build_cumulative(averaged)

    # ---- 4. D-values ----------------------------------------------------
    d_values: dict[int, float | None] = {
        p: _interp_percentile(cumulative, float(p)) for p in PERCENTILES
    }

    d10 = d_values.get(10)
    d16 = d_values.get(16)
    d30 = d_values.get(30)
    d60 = d_values.get(60)
    d84 = d_values.get(84)

    cu: float | None = None
    cc: float | None = None
    sorting: float | None = None

    if d10 and d10 > 0 and d60:
        cu = d60 / d10
    if d10 and d10 > 0 and d30 and d60 and d60 > 0:
        cc = (d30 ** 2) / (d10 * d60)
    if d16 is not None and d84 is not None:
        sorting = (d84 - d16) / 2.0

    # ---- 5. USDA fractions ----------------------------------------------
    cum_clay = _interp_cumulative_at(cumulative, CLAY_UPPER_UM)
    cum_silt = _interp_cumulative_at(cumulative, SILT_UPPER_UM)
    pct_clay = max(0.0, min(100.0, cum_clay))
    pct_silt = max(0.0, min(100.0, cum_silt - cum_clay))
    pct_sand = max(0.0, min(100.0, 100.0 - cum_silt))

    # ---- 6. Hydraulic properties ----------------------------------------
    porosity: float | None = None
    void_ratio: float | None = None
    k_kc: float | None = None
    k_hazen: float | None = None
    k_tz: float | None = None

    if rho_d is not None and gs is not None and gs > 0:
        n = 1.0 - rho_d / (gs * 1.0)   # ρ_w = 1.0 g/cm³
        n = max(0.0, min(0.999, n))
        porosity = n
        e = n / (1.0 - n)
        void_ratio = e

        if d10 and d10 > 0:
            d10_cm = d10 * 1e-4          # µm → cm
            d10_mm = d10 * 1e-3          # µm → mm

            # Kozeny-Carman (CGS, 20 °C)
            k_kc = (
                (d10_cm ** 2 / 180.0)
                * (n ** 3 / (1.0 - n) ** 2)
                * (KC_RHO_W * KC_G / KC_MU)
            )

            # Hazen: k [m/s] = C_H × D10[mm]²
            k_hazen = HAZEN_C_H * d10_mm ** 2

            # Terzaghi: k [cm/s] = C_S × (e³/(1+e)) × D10[cm]²
            k_tz = TERZAGHI_C_S * (e ** 3 / (1.0 + e)) * d10_cm ** 2
        else:
            warnings.append("D10 could not be interpolated — hydraulic conductivity skipped.")

    return LaserPSACalcResult(
        channels=averaged,
        cumulative=cumulative,
        d_values=d_values,
        cu=round(cu, 3) if cu is not None else None,
        cc=round(cc, 3) if cc is not None else None,
        sorting=round(sorting, 2) if sorting is not None else None,
        pct_clay=round(pct_clay, 2),
        pct_silt=round(pct_silt, 2),
        pct_sand=round(pct_sand, 2),
        porosity=round(porosity, 4) if porosity is not None else None,
        void_ratio=round(void_ratio, 4) if void_ratio is not None else None,
        k_kozeny_carman_cm_s=k_kc,
        k_hazen_m_s=k_hazen,
        k_terzaghi_cm_s=k_tz,
        warnings=warnings,
    )
