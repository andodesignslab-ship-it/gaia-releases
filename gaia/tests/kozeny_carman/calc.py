"""
Kozeny–Carman hydraulic conductivity — pure calculations (no Qt, no I/O).

PSD-only:
    n   = 1 − ρd/(Gs·ρw)
    k20 = (ρw·g/μ) · n³/(1−n)² · D10²/180

Organic-corrected (LOI available):
    ρd  either measured (Density test) or estimated from LOI with the
        Adams (1973) mixing model:  1/ρd = f/ρ_OM + (1−f)/ρ_min,  f = LOI/100
    n   either Gs-based  n = 1 − ρd/(Gs·ρw)
        or WHC-based     n = (WHC/100)·ρd/ρw
        where WHC is measured (WHC test) or estimated from LOI by inverting
        the saturating fit  SOM = a·WHC/(b + WHC)  →  WHC = b·SOM/(a − SOM)
    Each (ρd, n) route gives its own k20; one route is adopted.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from .protocol import (
    KC_CONSTANT, KC_G, KC_MU, KC_RHO_W, RHO_W_POROSITY,
    RHO_D_MEASURED, RHO_D_ESTIMATED, N_FROM_GS, N_FROM_WHC, N_MEASURED, ROUTES,
    route_key, route_label,
)


# ---------------------------------------------------------------------------
# D10 extraction from upstream PSD records
# ---------------------------------------------------------------------------

def interpolate_d_at_pct(
    diameters_mm: list[float], pct_finer: list[float], target_pct: float,
) -> float | None:
    """Diameter (mm) at target % finer, log-linear in diameter.

    Points need not be sorted. Returns None when the target lies outside
    the measured % finer range (no extrapolation).
    """
    pairs = sorted(
        (float(d), float(p)) for d, p in zip(diameters_mm, pct_finer)
        if d is not None and p is not None and float(d) > 0
    )
    if len(pairs) < 2:
        return None
    for (d_lo, n_lo), (d_hi, n_hi) in zip(pairs, pairs[1:]):
        lo, hi = min(n_lo, n_hi), max(n_lo, n_hi)
        if lo <= target_pct <= hi and n_hi != n_lo:
            t = (target_pct - n_lo) / (n_hi - n_lo)
            return math.exp(math.log(d_lo) + t * (math.log(d_hi) - math.log(d_lo)))
    return None


def d10_from_sieve(record: dict[str, Any] | None) -> float | None:
    """D10 (mm) from a Sieve record: combined curve first, else sieve-only D10."""
    if not record:
        return None
    res = record.get("results") or {}
    Ds, Ns = res.get("combined_Ds"), res.get("combined_Ns")
    if Ds and Ns:
        d = interpolate_d_at_pct(Ds, Ns, 10.0)
        if d is not None:
            return d
    d10 = res.get("D10")
    return float(d10) if d10 else None


def d10_from_hydrometer(record: dict[str, Any] | None) -> float | None:
    """D10 (mm) interpolated from hydrometer readings (Dm_mm, Nm_pct)."""
    if not record:
        return None
    readings = (record.get("results") or {}).get("readings") or []
    Ds = [r.get("Dm_mm") for r in readings]
    Ns = [r.get("Nm_pct") for r in readings]
    return interpolate_d_at_pct(Ds, Ns, 10.0)


def d10_from_laser(record: dict[str, Any] | None) -> float | None:
    """D10 (mm) from a Laser PSA record (stored in µm)."""
    if not record:
        return None
    d_values = (record.get("results") or {}).get("d_values") or {}
    v = d_values.get("10", d_values.get(10))
    return float(v) / 1000.0 if v else None


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def porosity_from_gs(rho_d: float, gs: float, rho_w: float = RHO_W_POROSITY) -> float:
    return 1.0 - rho_d / (gs * rho_w)


def porosity_from_whc(whc_pct: float, rho_d: float, rho_w: float = RHO_W_POROSITY) -> float:
    return (whc_pct / 100.0) * rho_d / rho_w


def k_kozeny_carman(d10_mm: float, n: float) -> float:
    """k20 in cm/s. D10 in mm, n as a fraction (0 < n < 1)."""
    d10_cm = d10_mm / 10.0
    return (KC_RHO_W * KC_G / KC_MU) * (n ** 3 / (1.0 - n) ** 2) * (d10_cm ** 2 / KC_CONSTANT)


def rho_d_adams(loi_pct: float, rho_om: float, rho_min: float) -> float:
    """Adams (1973): 1/ρd = f/ρ_OM + (1−f)/ρ_min, f = LOI/100."""
    f = loi_pct / 100.0
    return 1.0 / (f / rho_om + (1.0 - f) / rho_min)


def whc_from_loi(loi_pct: float, a: float, b: float) -> float | None:
    """Invert SOM = a·WHC/(b + WHC) → WHC = b·SOM/(a − SOM). None if SOM ≥ a."""
    if loi_pct >= a:
        return None
    return b * loi_pct / (a - loi_pct)


def _valid_n(n: float | None) -> bool:
    return n is not None and 0.0 < n < 1.0


# ---------------------------------------------------------------------------
# PSD-only result
# ---------------------------------------------------------------------------

@dataclass
class KCResult:
    d10_mm: float | None
    d10_source: str | None
    rho_d: float | None
    gs: float | None
    gs_source: str
    porosity: float | None
    void_ratio: float | None
    k20_cm_s: float | None
    warnings: list[str] = field(default_factory=list)
    rho_d_source: str | None = None      # e.g. "Density test", "Moisture Content"
    n_source: str | None = None          # N_FROM_GS | N_MEASURED

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_kc_psd(
    d10_mm: float | None,
    d10_source: str | None,
    rho_d: float | None,
    gs: float | None,
    gs_source: str,
    *,
    rho_d_source: str | None = None,
    n_measured: float | None = None,
    use_measured_n: bool = True,
) -> KCResult:
    """Porosity: a measured n (Density, saturated specimen) is used when
    available and `use_measured_n`; otherwise n = 1 − ρd/(Gs·ρw)."""
    warnings: list[str] = []
    n = e = k = None
    n_src = None
    if d10_mm is None or d10_mm <= 0:
        warnings.append("D10 not available — PSD curve does not reach 10 % finer, "
                        "or no PSD test recorded.")
        d10_mm = None
    if use_measured_n and _valid_n(n_measured):
        n, n_src = float(n_measured), N_MEASURED
        if gs is None or gs <= 0:
            gs = None
    else:
        if rho_d is None:
            warnings.append("Dry density pending — record Density, or MC with "
                            "specimen volume.")
        if gs is None or gs <= 0:
            warnings.append("Gs not available — record SG or use an assumed Gs.")
            gs = None
        if rho_d is not None and gs:
            n = porosity_from_gs(rho_d, gs)
            n_src = N_FROM_GS
            if not _valid_n(n):
                warnings.append(f"Computed porosity n = {n:.4f} is outside 0–1; "
                                "check ρd and Gs.")
                n = n_src = None
    if n is not None:
        e = n / (1.0 - n)
    if n is not None and d10_mm:
        k = k_kozeny_carman(d10_mm, n)
    return KCResult(
        d10_mm=d10_mm, d10_source=d10_source, rho_d=rho_d, gs=gs,
        gs_source=gs_source, porosity=n, void_ratio=e, k20_cm_s=k,
        warnings=warnings, rho_d_source=rho_d_source, n_source=n_src,
    )


# ---------------------------------------------------------------------------
# Organic-corrected result
# ---------------------------------------------------------------------------

@dataclass
class KCRoute:
    key: str
    label: str
    rho_d_source: str
    n_source: str
    rho_d: float | None
    whc_pct: float | None
    whc_source: str | None
    porosity: float | None
    void_ratio: float | None
    k20_cm_s: float | None
    note: str = ""


@dataclass
class KCOrganicResult:
    d10_mm: float | None
    d10_source: str | None
    loi_pct: float | None
    f_om: float | None
    gs: float | None
    gs_source: str
    rho_d_measured: float | None
    rho_d_estimated: float | None
    whc_measured_pct: float | None
    whc_estimated_pct: float | None
    routes: list[KCRoute]
    adopted_key: str | None
    warnings: list[str] = field(default_factory=list)

    @property
    def adopted(self) -> KCRoute | None:
        return next((r for r in self.routes if r.key == self.adopted_key), None)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["adopted"] = asdict(self.adopted) if self.adopted else None
        return d


def default_route_order(whc_measured: bool) -> list[str]:
    """Measured data first: measured n → measured ρd + Gs → measured ρd + measured WHC →
    Adams ρd + Gs → Adams ρd + WHC → measured ρd + estimated WHC."""
    order = [route_key(RHO_D_MEASURED, N_MEASURED),
             route_key(RHO_D_MEASURED, N_FROM_GS)]
    if whc_measured:
        order.append(route_key(RHO_D_MEASURED, N_FROM_WHC))
    order += [route_key(RHO_D_ESTIMATED, N_FROM_GS),
              route_key(RHO_D_ESTIMATED, N_FROM_WHC)]
    if not whc_measured:
        order.append(route_key(RHO_D_MEASURED, N_FROM_WHC))
    return order


def compute_kc_organic(
    d10_mm: float | None,
    d10_source: str | None,
    loi_pct: float | None,
    gs: float | None,
    gs_source: str,
    rho_d_measured: float | None,
    whc_measured_pct: float | None,
    reference: dict[str, Any],
    preferred_route: str | None = None,
    n_measured: float | None = None,
) -> KCOrganicResult:
    """Evaluate every (ρd source × n method) route and pick one to adopt.

    A preferred_route that produced a valid k overrides the default order.
    """
    warnings: list[str] = []
    rho_rel = reference["rho_d_relation"]
    whc_rel = reference["whc_relation"]

    if loi_pct is None:
        warnings.append("LOI not recorded — organic correction unavailable.")
    if d10_mm is None or d10_mm <= 0:
        warnings.append("D10 not available — PSD curve does not reach 10 % finer, "
                        "or no PSD test recorded.")
        d10_mm = None
    if gs is None or gs <= 0:
        gs = None

    f_om = loi_pct / 100.0 if loi_pct is not None else None

    rho_d_est = None
    whc_est = None
    if loi_pct is not None:
        lo, hi = rho_rel.get("loi_min"), rho_rel.get("loi_max")
        if lo is not None and hi is not None and not (lo <= loi_pct <= hi):
            warnings.append(f"LOI {loi_pct:.1f} % is outside the ρd–OM calibration "
                            f"range ({lo:g}–{hi:g} %); Adams estimate is extrapolated.")
        rho_d_est = rho_d_adams(loi_pct, float(rho_rel["rho_om"]), float(rho_rel["rho_min"]))
        lo, hi = whc_rel.get("loi_min"), whc_rel.get("loi_max")
        if lo is not None and hi is not None and not (lo <= loi_pct <= hi):
            warnings.append(f"LOI {loi_pct:.1f} % is outside the SOM–WHC calibration "
                            f"range ({lo:g}–{hi:g} %); WHC estimate is extrapolated.")
        whc_est = whc_from_loi(loi_pct, float(whc_rel["a"]), float(whc_rel["b"]))

    whc_used = whc_measured_pct if whc_measured_pct is not None else whc_est
    whc_src = ("measured" if whc_measured_pct is not None
               else "from LOI" if whc_est is not None else None)

    routes: list[KCRoute] = []
    for rho_src, n_src in ROUTES:
        rho = rho_d_measured if rho_src == RHO_D_MEASURED else rho_d_est
        n = None
        note = ""
        whc_r = whc_used if n_src == N_FROM_WHC else None
        whc_s = whc_src if n_src == N_FROM_WHC else None
        if rho is None:
            note = ("Density test not recorded" if rho_src == RHO_D_MEASURED
                    else "LOI not recorded")
        elif n_src == N_MEASURED:
            if n_measured is None:
                note = "Porosity not measured (Density: mark specimen 100 % saturated)"
            else:
                n = float(n_measured)
        elif n_src == N_FROM_GS:
            if gs is None:
                note = "Gs not available"
            else:
                n = porosity_from_gs(rho, gs)
        else:
            if whc_used is None:
                note = "WHC not available"
            else:
                n = porosity_from_whc(whc_used, rho)
        e = k = None
        if n is not None and not _valid_n(n):
            note = f"n = {n:.3f} outside 0–1 (inconsistent inputs)"
            n = None
        if n is not None:
            e = n / (1.0 - n)
            if d10_mm is not None:
                k = k_kozeny_carman(d10_mm, n)
            else:
                note = "D10 not available"
        routes.append(KCRoute(
            key=route_key(rho_src, n_src), label=route_label(rho_src, n_src),
            rho_d_source=rho_src, n_source=n_src, rho_d=rho,
            whc_pct=whc_r, whc_source=whc_s,
            porosity=n, void_ratio=e, k20_cm_s=k, note=note,
        ))

    valid = {r.key for r in routes if r.k20_cm_s is not None}
    if preferred_route in valid:
        adopted = preferred_route
    else:
        adopted = next(
            (k for k in default_route_order(whc_measured_pct is not None) if k in valid),
            None,
        )
        if preferred_route and preferred_route not in valid:
            warnings.append("Selected route has no valid result; default route adopted.")

    return KCOrganicResult(
        d10_mm=d10_mm, d10_source=d10_source, loi_pct=loi_pct, f_om=f_om,
        gs=gs, gs_source=gs_source,
        rho_d_measured=rho_d_measured, rho_d_estimated=rho_d_est,
        whc_measured_pct=whc_measured_pct, whc_estimated_pct=whc_est,
        routes=routes, adopted_key=adopted, warnings=warnings,
    )
