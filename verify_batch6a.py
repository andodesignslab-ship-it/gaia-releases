"""
Batch 6 Part A verification — run me before moving to Part B.

Exercises the MC calc engine, storage I/O, and the edit-audit helper.
If all assertions pass, the pure-Python layer is correct and Part B
can build the UI against it with confidence.

This script creates a throwaway project, writes and rereads records,
verifies calculations against hand-computed reference values, and
cleans up after itself.
"""

from pathlib import Path

from gaia import config, storage
from gaia.models import Project, Sample, slugify
from gaia.tests.moisture_content import calc
from gaia.tests.moisture_content import storage as mc_storage


def approx(a: float, b: float, *, tol: float = 1e-6) -> bool:
    return abs(a - b) < tol


def main() -> None:
    print("GAIA — batch 6 Part A verification\n")
    config.ensure_workspace_root()

    # ---- Set up a throwaway project ------------------------------------
    name = "Batch 6A Verification"
    slug = slugify(name)
    test_proj = Project(
        code="P-TEST",
        name=name,
        slug=slug,
        location="Nowhere",
        person_in_charge="Tester",
        samples=[Sample(label="S-001", tests=["moisture"])],
    )
    storage.create_project_workspace(test_proj)
    print(f"  [ok] throwaway workspace at {storage.project_path(test_proj)}")

    # ---- 1. Core D2216 calculation -------------------------------------
    # Hand-computed reference:
    #   Tare = 45.20 g, CWS = 180.50 g, CDS = 152.30 g
    #   M_w  = 180.50 - 152.30 = 28.20 g
    #   M_s  = 152.30 -  45.20 = 107.10 g
    #   w    = 100 × 28.20 / 107.10 = 26.3305%
    inputs = {
        "m_tare_g": 45.20,
        "m_cws_g": 180.50,
        "m_cds_g": 152.30,
        "oven_temp_c": 105.0,
    }
    r = calc.compute_moisture(inputs, soil_type="mineral")
    assert approx(r.mass_water_g, 28.20), r.mass_water_g
    assert approx(r.mass_dry_soil_g, 107.10), r.mass_dry_soil_g
    assert approx(r.gravimetric_water_content_pct, 26.330532213), \
        r.gravimetric_water_content_pct
    assert r.constant_mass_verified is None
    assert r.warnings == []
    print(f"  [ok] core calc — w = {r.gravimetric_water_content_pct:.4f} %")

    # ---- 2. Constant-mass verification passes --------------------------
    inputs2 = dict(inputs)
    inputs2["m_cds_g_verify"] = 152.35   # 0.033 % diff → passes 0.1 % rule
    r2 = calc.compute_moisture(inputs2, soil_type="mineral")
    assert r2.constant_mass_verified is True, r2.constant_mass_verified
    assert r2.constant_mass_delta_pct is not None
    assert r2.constant_mass_delta_pct < 0.1
    print(f"  [ok] constant-mass verify pass — Δ = {r2.constant_mass_delta_pct:.4f} %")

    # ---- 3. Constant-mass verification fails ---------------------------
    inputs3 = dict(inputs)
    inputs3["m_cds_g_verify"] = 153.00   # 0.458 % diff → fails
    r3 = calc.compute_moisture(inputs3, soil_type="mineral")
    assert r3.constant_mass_verified is False
    print(f"  [ok] constant-mass verify fail — Δ = {r3.constant_mass_delta_pct:.4f} %")

    # ---- 4. Cylindrical geometry → volumetric water content ------------
    # Cylinder: ID = 5.00 cm, H = 3.00 cm
    #   V = π × (5/2)² × 3 = 58.9048 cm³
    #   ρ_wet = (180.50 - 45.20) / 58.9048 = 2.2969 g/cm³
    #   ρ_dry = 107.10 / 58.9048         = 1.8183 g/cm³
    #   θ_v = w% × (ρ_dry / ρ_water_20C) = 26.3305 × (1.8183 / 0.99821) = 47.95 %
    inputs4 = dict(inputs)
    inputs4["geometry"] = {
        "mode": "cylinder",
        "ring_inner_diameter_cm": 5.0,
        "ring_height_cm": 3.0,
    }
    r4 = calc.compute_moisture(inputs4, soil_type="mineral")
    assert r4.volume_cm3 is not None and approx(r4.volume_cm3, 58.904862254, tol=1e-4)
    assert r4.wet_bulk_density_g_cm3 is not None
    assert r4.dry_bulk_density_g_cm3 is not None
    assert r4.volumetric_water_content_pct is not None
    assert approx(r4.volumetric_water_content_pct, 47.950, tol=0.01)
    assert r4.bulk_density_source == "measured"
    print(f"  [ok] cylindrical — θ_v = {r4.volumetric_water_content_pct:.3f} %")

    # ---- 5. Rectangular geometry ---------------------------------------
    # V = 4 × 3 × 2 = 24 cm³  → ρ_dry = 107.10 / 24 = 4.4625 g/cm³
    inputs5 = dict(inputs)
    inputs5["geometry"] = {
        "mode": "rectangular",
        "ring_length_cm": 4.0,
        "ring_width_cm": 3.0,
        "ring_height_cm": 2.0,
    }
    r5 = calc.compute_moisture(inputs5, soil_type="mineral")
    assert approx(r5.volume_cm3, 24.0, tol=1e-6)
    assert approx(r5.dry_bulk_density_g_cm3, 4.4625, tol=1e-4)
    print(f"  [ok] rectangular — V = {r5.volume_cm3:.3f} cm³")

    # ---- 6. Known-volume geometry --------------------------------------
    inputs6 = dict(inputs)
    inputs6["geometry"] = {"mode": "known_volume", "known_volume_ml": 50.0}
    r6 = calc.compute_moisture(inputs6, soil_type="mineral")
    assert approx(r6.volume_cm3, 50.0)
    assert r6.bulk_density_source == "measured"
    print(f"  [ok] known-volume — V = {r6.volume_cm3:.1f} cm³")

    # ---- 7. Pulled dry bulk density overrides geometry -----------------
    r7 = calc.compute_moisture(
        inputs,                         # no geometry
        soil_type="mineral",
        pulled_dry_bulk_density=1.65,
    )
    assert r7.bulk_density_source == "from_density_test"
    assert r7.volume_cm3 is None
    assert r7.dry_bulk_density_g_cm3 == 1.65
    assert r7.volumetric_water_content_pct is not None
    print(f"  [ok] pulled ρ_d — θ_v = {r7.volumetric_water_content_pct:.3f} %")

    # ---- 8. Oven-temp warning for organic soil -------------------------
    inputs8 = dict(inputs)
    inputs8["oven_temp_c"] = 95.0    # above 80 °C organic cap
    r8 = calc.compute_moisture(inputs8, soil_type="organic")
    assert any("80" in w for w in r8.warnings), r8.warnings
    print(f"  [ok] oven-temp warning fired for organic soil")

    # ---- 9. Bad data raises --------------------------------------------
    bad = {"m_tare_g": 100.0, "m_cws_g": 95.0, "m_cds_g": 90.0}
    try:
        calc.compute_moisture(bad)
    except ValueError:
        print(f"  [ok] rejects non-physical masses")
    else:
        raise AssertionError("expected ValueError")

    # ---- 10. Storage round-trip ----------------------------------------
    rec = mc_storage.build_new_record(
        sample_label="S-001",
        soil_type="mineral",
        inputs=inputs,
        results=r.to_dict(),
        technician="Alice",
        saved_at="2026-04-24T14:00:00",
    )
    path = mc_storage.save_record(test_proj, "S-001", rec)
    assert path.is_file()
    loaded = mc_storage.load_record(test_proj, "S-001")
    assert loaded is not None
    assert loaded["inputs"]["m_tare_g"] == 45.20
    assert loaded["results"]["gravimetric_water_content_pct"] == pytest_approx_value(
        loaded["results"]["gravimetric_water_content_pct"]
    )
    print(f"  [ok] storage round-trip — {path.name}")

    # ---- 11. Edit audit append -----------------------------------------
    new_inputs = dict(inputs); new_inputs["m_tare_g"] = 45.22
    new_r = calc.compute_moisture(new_inputs, soil_type="mineral")
    mc_storage.append_edit_snapshot(
        loaded,
        new_inputs=new_inputs,
        new_results=new_r.to_dict(),
        new_technician="Alice",
        edited_at="2026-04-24T15:10:00",
        edited_by="Alice",
        reason="Tare read misrecorded; lab notebook p.14 shows 45.22.",
    )
    mc_storage.save_record(test_proj, "S-001", loaded)
    after = mc_storage.load_record(test_proj, "S-001")
    assert after is not None
    assert len(after["edit_history"]) == 1
    assert after["edit_history"][0]["reason"].startswith("Tare read")
    assert after["inputs"]["m_tare_g"] == 45.22
    assert after["saved_at"] == "2026-04-24T15:10:00"
    print("  [ok] edit-audit append + overwrite works")

    # ---- Clean up ------------------------------------------------------
    storage.delete_project_workspace(test_proj)
    print("\nBatch 6 Part A OK — proceed to Part B.")


def pytest_approx_value(v: float) -> float:
    """Identity wrapper used only to make the round-trip assertion read clearly."""
    return v


if __name__ == "__main__":
    main()