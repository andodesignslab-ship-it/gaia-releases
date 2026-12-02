"""
Kozeny–Carman — cross-test pulls (read-only I/O, no Qt).

Collects everything the KC calculation needs for one sample from the
other tests' saved records. Missing upstream records come back as None
so the UI / PDF can show "Pending — <test> not yet recorded".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...models import Project
from . import calc
from .protocol import D10_SOURCES


@dataclass
class SampleInputs:
    d10_mm: dict[str, float | None] = field(default_factory=dict)  # by source id
    d10_record_present: dict[str, bool] = field(default_factory=dict)
    rho_d: float | None = None
    gs_measured: float | None = None
    loi_pct: float | None = None
    whc_pct: float | None = None

    def available_d10_sources(self) -> list[str]:
        return [s for s in D10_SOURCES if self.d10_mm.get(s)]


def _storage_module(test_pkg: str):
    # Static imports so PyInstaller bundles them.
    from ..sieve_analysis import storage as sieve_s
    from ..hydrometer import storage as hydro_s
    from ..laser_psa import storage as laser_s
    from ..density import storage as density_s
    from ..specific_gravity import storage as sg_s
    from ..loi import storage as loi_s
    from ..whc import storage as whc_s
    return {
        "sieve_analysis": sieve_s, "hydrometer": hydro_s, "laser_psa": laser_s,
        "density": density_s, "specific_gravity": sg_s, "loi": loi_s, "whc": whc_s,
    }[test_pkg]


def _safe_load(test_pkg: str, project: Project, label: str) -> dict[str, Any] | None:
    try:
        return _storage_module(test_pkg).load_record(project, label)
    except Exception:  # noqa: BLE001 — a corrupt upstream file must not crash the tab
        return None


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def gather(project: Project, sample_label: str) -> SampleInputs:
    si = SampleInputs()

    sieve = _safe_load("sieve_analysis", project, sample_label)
    hydro = _safe_load("hydrometer", project, sample_label)
    laser = _safe_load("laser_psa", project, sample_label)
    si.d10_record_present = {
        "sieve_analysis": sieve is not None,
        "hydrometer":     hydro is not None,
        "laser_psa":      laser is not None,
    }
    si.d10_mm = {
        "sieve_analysis": calc.d10_from_sieve(sieve),
        "hydrometer":     calc.d10_from_hydrometer(hydro),
        "laser_psa":      calc.d10_from_laser(laser),
    }

    den = _safe_load("density", project, sample_label)
    if den:
        si.rho_d = _num((den.get("results") or {}).get("dry_bulk_density_g_cm3"))

    sg = _safe_load("specific_gravity", project, sample_label)
    if sg:
        si.gs_measured = _num((sg.get("results") or {}).get("gs_at_20c_reported"))

    loi = _safe_load("loi", project, sample_label)
    if loi:
        si.loi_pct = _num((loi.get("results") or {}).get("mean_loi_pct"))

    whc = _safe_load("whc", project, sample_label)
    if whc:
        si.whc_pct = _num((whc.get("results") or {}).get("mean_whc_pct"))

    return si
