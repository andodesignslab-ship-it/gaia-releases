"""
Project-level CSV export — one row per sample, one column per result value.

Output: <project>/reports/project_summary.csv
        UTF-8 BOM so Excel opens it correctly without import dialogs.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from ..models import Project
from .. import storage as _root_storage
from ..tests.moisture_content import storage as mc_storage
from ..tests.density import storage as density_storage
from ..tests.specific_gravity import storage as sg_storage
from ..tests.ph import storage as ph_storage
from ..tests.whc import storage as whc_storage
from ..tests.loi import storage as loi_storage
from ..tests.laser_psa import storage as laser_storage
from ..tests.sieve_analysis import storage as sieve_storage
from ..tests.permeability_ch import storage as perm_ch_storage
from ..tests.permeability_fh import storage as perm_fh_storage


# Column order and header row
COLUMNS: list[str] = [
    "sample_id",
    # Moisture Content (ASTM D2216)
    "moisture_gravimetric_pct",
    "moisture_dry_bulk_density_gcm3",
    "moisture_volumetric_wc_pct",
    # Density (ASTM D7263 / D4254 / D4253)
    "density_wet_bulk_gcm3",
    "density_dry_bulk_gcm3",
    "density_max_dry_gcm3",
    "density_min_dry_gcm3",
    # Specific Gravity (ASTM D854)
    "specific_gravity_gs",
    # pH (ASTM D4972)
    "pH_water",
    "pH_CaCl2",
    # Water Holding Capacity
    "whc_mean_pct",
    "whc_60_pct",
    # Loss on Ignition (ASTM D7348)
    "loi_mean_pct",
    # Laser PSA (volume-based, diameters in µm)
    "laser_d10_um",
    "laser_d30_um",
    "laser_d50_um",
    "laser_d60_um",
    "laser_d90_um",
    "laser_Cu",
    "laser_Cc",
    "laser_clay_pct",
    "laser_silt_pct",
    "laser_sand_pct",
    "laser_k_hazen_ms",
    "laser_k_terzaghi_cms",
    # Sieve Analysis (ASTM D422 / D6913, diameters in mm)
    "sieve_D10_mm",
    "sieve_D30_mm",
    "sieve_D60_mm",
    "sieve_Cu",
    "sieve_Cc",
    "sieve_recovery_pct",
    # Permeability — Constant Head (ASTM D2434)
    "perm_ch_mean_k20_cms",
    "perm_ch_std_k20_cms",
    # Permeability — Falling Head (ASTM D5084)
    "perm_fh_mean_k20_cms",
    "perm_fh_std_k20_cms",
]


def _fmt(v: Any, dec: int = 4) -> str:
    if v is None:
        return ""
    try:
        return f"{float(v):.{dec}f}"
    except (TypeError, ValueError):
        return str(v) if v != "" else ""


def _dval(d_values: dict, key: int) -> str:
    """Extract a d_values entry — JSON stores int keys as strings."""
    v = d_values.get(str(key)) or d_values.get(key)
    return _fmt(v, 4)


def _collect_row(project: Project, sample_label: str) -> dict[str, str]:
    row: dict[str, str] = {c: "" for c in COLUMNS}
    row["sample_id"] = sample_label

    # ── Moisture Content ──────────────────────────────────────────────
    rec = mc_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["moisture_gravimetric_pct"]       = _fmt(r.get("gravimetric_water_content_pct"), 2)
        row["moisture_dry_bulk_density_gcm3"] = _fmt(r.get("dry_bulk_density_g_cm3"), 4)
        row["moisture_volumetric_wc_pct"]     = _fmt(r.get("volumetric_water_content_pct"), 2)

    # ── Density ───────────────────────────────────────────────────────
    rec = density_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["density_wet_bulk_gcm3"] = _fmt(r.get("wet_bulk_density_g_cm3"), 4)
        row["density_dry_bulk_gcm3"] = _fmt(r.get("dry_bulk_density_g_cm3"), 4)
        row["density_max_dry_gcm3"]  = _fmt(r.get("max_dry_bulk_density_g_cm3"), 4)
        row["density_min_dry_gcm3"]  = _fmt(r.get("min_dry_bulk_density_g_cm3"), 4)

    # ── Specific Gravity ──────────────────────────────────────────────
    rec = sg_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["specific_gravity_gs"] = _fmt(r.get("gs_at_20c_reported"), 4)

    # ── pH ────────────────────────────────────────────────────────────
    rec = ph_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["pH_water"] = _fmt(r.get("ph_water_avg"), 2)
        row["pH_CaCl2"] = _fmt(r.get("ph_cacl2_avg"), 2)

    # ── WHC ───────────────────────────────────────────────────────────
    rec = whc_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["whc_mean_pct"] = _fmt(r.get("mean_whc_pct"), 2)
        row["whc_60_pct"]   = _fmt(r.get("whc_60_pct"),   2)

    # ── LOI ───────────────────────────────────────────────────────────
    rec = loi_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["loi_mean_pct"] = _fmt(r.get("mean_loi_pct"), 2)

    # ── Laser PSA ─────────────────────────────────────────────────────
    rec = laser_storage.load_record(project, sample_label)
    if rec:
        r  = rec.get("results", {})
        dv = r.get("d_values") or {}
        row["laser_d10_um"]         = _dval(dv, 10)
        row["laser_d30_um"]         = _dval(dv, 30)
        row["laser_d50_um"]         = _dval(dv, 50)
        row["laser_d60_um"]         = _dval(dv, 60)
        row["laser_d90_um"]         = _dval(dv, 90)
        row["laser_Cu"]             = _fmt(r.get("cu"), 3)
        row["laser_Cc"]             = _fmt(r.get("cc"), 3)
        row["laser_clay_pct"]       = _fmt(r.get("pct_clay"), 2)
        row["laser_silt_pct"]       = _fmt(r.get("pct_silt"), 2)
        row["laser_sand_pct"]       = _fmt(r.get("pct_sand"), 2)
        row["laser_k_hazen_ms"]     = _fmt(r.get("k_hazen_m_s"), 8)
        row["laser_k_terzaghi_cms"] = _fmt(r.get("k_terzaghi_cm_s"), 8)

    # ── Sieve Analysis ────────────────────────────────────────────────
    rec = sieve_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["sieve_D10_mm"]       = _fmt(r.get("D10"), 4)
        row["sieve_D30_mm"]       = _fmt(r.get("D30"), 4)
        row["sieve_D60_mm"]       = _fmt(r.get("D60"), 4)
        row["sieve_Cu"]           = _fmt(r.get("Cu"), 3)
        row["sieve_Cc"]           = _fmt(r.get("Cc"), 3)
        row["sieve_recovery_pct"] = _fmt(r.get("recovery_pct"), 1)

    # ── Permeability CH ───────────────────────────────────────────────
    rec = perm_ch_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["perm_ch_mean_k20_cms"] = _fmt(r.get("mean_k_20"), 8)
        row["perm_ch_std_k20_cms"]  = _fmt(r.get("std_k_20"),  8)

    # ── Permeability FH ───────────────────────────────────────────────
    rec = perm_fh_storage.load_record(project, sample_label)
    if rec:
        r = rec.get("results", {})
        row["perm_fh_mean_k20_cms"] = _fmt(r.get("mean_k_20"), 8)
        row["perm_fh_std_k20_cms"]  = _fmt(r.get("std_k_20"),  8)

    return row


def csv_path(project: Project) -> Path:
    return _root_storage.project_path(project) / "reports" / "project_summary.csv"


def generate_csv(project: Project) -> Path:
    """Write project_summary.csv and return its path."""
    out = csv_path(project)
    out.parent.mkdir(parents=True, exist_ok=True)

    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for sample in sorted(project.samples, key=lambda s: s.label):
            writer.writerow(_collect_row(project, sample.label))

    return out
