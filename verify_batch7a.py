"""
Batch 7 Part A verification — run before Part B.

Exercises the Density calc engine and storage I/O against
hand-computed reference values. Every path through the calc must be
reachable from this script; once it prints all [ok] lines we know the
pure-Python layer of Density is correct and can safely be wrapped in
UI in Part B.
"""

from math import pi, isclose

from gaia import config, storage
from gaia.models import Project, Sample, slugify
from gaia.tests.density import calc
from gaia.tests.density import storage as d_storage


def approx(a: float, b: float, *, tol: float = 1e-6) -> bool:
    return abs(a - b) < tol


def main() -> None:
    print("GAIA — batch 7 Part A verification\n")
    config.ensure_workspace_root()

    proj = Project(
        code="P-TEST7",
        name="Batch 7A Verification",
        slug=slugify("Batch 7A Verification"),
        location="Nowhere",
        person_in_charge="Tester",
        samples=[Sample(label="S-001", tests=["density"])],
    )
    storage.create_project_workspace(proj)
    print(f"  [ok] throwaway workspace at {storage.project_path(proj)}")

    # ---- 1. Wet bulk density — cylindrical ring -----------------------
    # Cylinder: ID=5.00 cm, H=3.00 cm → V = π·(5/2)²·3 = 58.9048 cm³
    # Ring empty = 120.00 g, ring + wet = 250.00 g → M_wet = 130.00 g
    # ρ_wet = 130 / 58.9048 = 2.2070 g/cm³
    inputs_wet_only = {
        "wet_bulk": {
            "geometry": {
                "mode": "cylinder",
                "ring_inner_diameter_cm": 5.0,
                "ring_height_cm": 3.0,
            },
            "ring_mass_empty_g": 120.0,
            "ring_plus_wet_soil_g": 250.0,
        },
    }
    r = calc.compute_density(inputs_wet_only)
    V_expected = pi * 2.5 * 2.5 * 3.0
    assert approx(r.wet_specimen_volume_cm3, V_expected, tol=1e-4), \
        r.wet_specimen_volume_cm3
    assert approx(r.mass_wet_soil_g, 130.0)
    assert approx(r.wet_bulk_density_g_cm3, 130.0 / V_expected, tol=1e-6)
    assert r.dry_bulk_density_g_cm3 is None   # no w supplied
    assert r.w_source is None
    print(f"  [ok] ρ_wet only — {r.wet_bulk_density_g_cm3:.4f} g/cm³")

    # ---- 2. Wet + dry with pulled w ------------------------------------
    # Same wet inputs, w = 18.50 %
    # ρ_d = 2.2070 / (1 + 0.185) = 1.8624 g/cm³
    r2 = calc.compute_density(inputs_wet_only, w_pct_from_mc=18.5)
    rho_wet = 130.0 / V_expected
    rho_d_expected = rho_wet / 1.185
    assert approx(r2.dry_bulk_density_g_cm3, rho_d_expected, tol=1e-6), \
        r2.dry_bulk_density_g_cm3
    assert r2.w_used_pct == 18.5
    assert r2.w_source == "mc_record"
    print(f"  [ok] ρ_d with MC pull — {r2.dry_bulk_density_g_cm3:.4f} g/cm³")

    # ---- 3. Max density — vibratory ------------------------------------
    # Mold V = 2830.0 cm³, mold empty = 4500.0 g, mold + compacted = 10500.0 g
    # M_s = 6000.0 g → ρ_d,max = 6000 / 2830 = 2.1201 g/cm³
    inputs_max = dict(inputs_wet_only)
    inputs_max["max_density"] = {
        "mold_volume_cm3": 2830.0,
        "mold_mass_empty_g": 4500.0,
        "mass_mold_plus_dry_soil_g": 10500.0,
    }
    r3 = calc.compute_density(inputs_max, w_pct_from_mc=18.5)
    assert approx(r3.max_specimen_dry_mass_g, 6000.0)
    assert approx(r3.max_dry_bulk_density_g_cm3, 6000.0 / 2830.0, tol=1e-6)
    print(
        f"  [ok] ρ_d,max — {r3.max_dry_bulk_density_g_cm3:.4f} g/cm³"
    )

    # ---- 4. Min density — vibratory ------------------------------------
    # Mold V = 2830.0 mL, empty = 4500.0 g, mold + loose = 8500.0 g
    # M_s = 4000.0 g → ρ_d,min = 4000 / 2830 = 1.4134 g/cm³
    inputs_full = dict(inputs_max)
    inputs_full["min_density"] = {
        "mold_volume_cm3": 2830.0,
        "mold_mass_empty_g": 4500.0,
        "mass_mold_plus_loose_soil_g": 8500.0,
    }
    
    r4 = calc.compute_density(inputs_full, w_pct_from_mc=18.5)
    assert approx(r4.min_dry_bulk_density_g_cm3, 4000.0 / 2830.0, tol=1e-6)
    print(
        f"  [ok] ρ_d,min — {r4.min_dry_bulk_density_g_cm3:.4f} g/cm³"
    )

    # ---- 5. Theoretical max + relative density -------------------------
    # Gs = 2.68 → ρ_d,tmax = 2.68 × 0.99821 = 2.6752 g/cm³
    # ρ_d = 1.8624, ρ_d,min = 1.4134, ρ_d,max = 2.1201
    # Dr = 100 × 2.1201 × (1.8624 - 1.4134) / (1.8624 × (2.1201 - 1.4134))
    #    = 100 × 2.1201 × 0.4490 / (1.8624 × 0.7067)
    #    = 100 × 0.9519 / 1.3161
    #    ≈ 72.3 %
    r5 = calc.compute_density(
        inputs_full, w_pct_from_mc=18.5, gs_from_sg=2.68,
    )
    tmax_expected = 2.68 * calc.RHO_WATER_20C
    assert approx(
        r5.theoretical_max_dry_density_g_cm3, tmax_expected, tol=1e-6
    )
    assert r5.gs_source == "sg_record"
    assert r5.relative_density_pct is not None
    # Relative density within 0.5 % of the by-hand value above.
    assert abs(r5.relative_density_pct - 72.3) < 0.5, r5.relative_density_pct
    print(
        f"  [ok] ρ_d,tmax {r5.theoretical_max_dry_density_g_cm3:.4f} g/cm³  "
        f"·  Dr {r5.relative_density_pct:.2f} %"
    )

    # ---- 6. Rectangular ring path --------------------------------------
    # L×W×H = 4×3×2 → V = 24 cm³
    inputs_rect = {
        "wet_bulk": {
            "geometry": {
                "mode": "rectangular",
                "ring_length_cm": 4.0,
                "ring_width_cm": 3.0,
                "ring_height_cm": 2.0,
            },
            "ring_mass_empty_g": 40.0,
            "ring_plus_wet_soil_g": 90.0,
        },
    }
    r6 = calc.compute_density(inputs_rect)
    assert approx(r6.wet_specimen_volume_cm3, 24.0)
    assert approx(r6.wet_bulk_density_g_cm3, 50.0 / 24.0)
    print(f"  [ok] rectangular ring — V = {r6.wet_specimen_volume_cm3} cm³")

    # ---- 7. Known-volume ring path -------------------------------------
    inputs_kv = {
        "wet_bulk": {
            "geometry": {
                "mode": "known_volume",
                "known_volume_ml": 60.0,
            },
            "ring_mass_empty_g": 30.0,
            "ring_plus_wet_soil_g": 150.0,
        },
    }
    r7 = calc.compute_density(inputs_kv)
    assert approx(r7.wet_specimen_volume_cm3, 60.0)
    assert approx(r7.wet_bulk_density_g_cm3, 120.0 / 60.0)
    print(f"  [ok] known-volume ring — ρ_wet = {r7.wet_bulk_density_g_cm3}")

    # ---- 8. Empty inputs — nothing computed, no crash ------------------
    r8 = calc.compute_density({})
    assert r8.wet_bulk_density_g_cm3 is None
    assert r8.dry_bulk_density_g_cm3 is None
    assert r8.relative_density_pct is None
    assert r8.warnings == []
    print("  [ok] empty inputs produce empty result, no warnings")

    # ---- 9. Non-physical masses warn instead of raising ----------------
    bad_wet = {
        "wet_bulk": {
            "geometry": {
                "mode": "cylinder",
                "ring_inner_diameter_cm": 5.0,
                "ring_height_cm": 3.0,
            },
            "ring_mass_empty_g": 200.0,
            "ring_plus_wet_soil_g": 150.0,   # smaller than empty!
        },
    }
    r9 = calc.compute_density(bad_wet)
    assert r9.wet_bulk_density_g_cm3 is None
    assert any("not greater" in w for w in r9.warnings)
    print(f"  [ok] bad ordering warned: '{r9.warnings[0]}'")

    # ---- 10. Sanity warning for out-of-range density -------------------
    # Ring V = 58.9 cm³, ring + wet = 500 → wet soil = 380 → ρ ≈ 6.45 (impossible)
    crazy = {
        "wet_bulk": {
            "geometry": {
                "mode": "cylinder",
                "ring_inner_diameter_cm": 5.0,
                "ring_height_cm": 3.0,
            },
            "ring_mass_empty_g": 120.0,
            "ring_plus_wet_soil_g": 500.0,
        },
    }
    r10 = calc.compute_density(crazy)
    assert any("plausible range" in w for w in r10.warnings), r10.warnings
    print(f"  [ok] sanity warning fired for implausible ρ_wet")

    # ---- 11. Physical-ordering warning: ρ_d > ρ_d,tmax -----------------
    # Construct inputs so ρ_d > Gs × ρ_water (impossible).
    # ρ_wet = 2.5, w = 5 % → ρ_d = 2.381; Gs = 2.30 → ρ_d,tmax = 2.296. ρ_d > tmax.
    # Use a known-volume ring for clean numbers.
    crazy2 = {
        "wet_bulk": {
            "geometry": {"mode": "known_volume", "known_volume_ml": 100.0},
            "ring_mass_empty_g": 0.0,
            "ring_plus_wet_soil_g": 250.0,
        },
    }
    r11 = calc.compute_density(crazy2, w_pct_from_mc=5.0, gs_from_sg=2.30)
    assert any("ρ_d,tmax" in w for w in r11.warnings), r11.warnings
    print(f"  [ok] ρ_d > ρ_d,tmax warning fired")

    # ---- 12. Storage round-trip ---------------------------------------
    rec = d_storage.build_new_record(
        sample_label="S-001",
        soil_type="mineral",
        inputs=inputs_full,
        results=r5.to_dict(),
        technician="Alice",
        saved_at="2026-04-24T14:00:00",
        balance_equipment_id="bal-1",
        max_mold_equipment_id="mold-1",
        min_mold_source="same_as_max",
        sections_included=["wet_bulk", "max_density", "min_density", "tmax"],
    )
    path = d_storage.save_record(proj, "S-001", rec)
    loaded = d_storage.load_record(proj, "S-001")
    assert loaded is not None
    assert loaded["min_mold_source"] == "same_as_max"
    assert loaded["sections_included"] == [
        "wet_bulk", "max_density", "min_density", "tmax",
    ]
    assert isclose(
        loaded["results"]["relative_density_pct"],
        r5.relative_density_pct,
        abs_tol=1e-9,
    )
    print(f"  [ok] storage round-trip — {path.name}")

    # ---- 13. Edit audit append -----------------------------------------
    # Pretend the technician re-weighed the ring and caught an error.
    new_inputs = {
        "wet_bulk": {
            "geometry": {
                "mode": "cylinder",
                "ring_inner_diameter_cm": 5.0,
                "ring_height_cm": 3.0,
            },
            "ring_mass_empty_g": 119.80,   # corrected
            "ring_plus_wet_soil_g": 250.0,
        },
        "max_density": inputs_full["max_density"],
        "min_density": inputs_full["min_density"],
    }
    new_r = calc.compute_density(
        new_inputs, w_pct_from_mc=18.5, gs_from_sg=2.68,
    )
    d_storage.append_edit_snapshot(
        loaded,
        new_inputs=new_inputs,
        new_results=new_r.to_dict(),
        new_technician="Alice",
        edited_at="2026-04-24T15:30:00",
        edited_by="Alice",
        reason="Ring empty-mass misread; re-weighed 119.80 g.",
    )
    d_storage.save_record(proj, "S-001", loaded)
    after = d_storage.load_record(proj, "S-001")
    assert after is not None
    assert len(after["edit_history"]) == 1
    assert after["inputs"]["wet_bulk"]["ring_mass_empty_g"] == 119.80
    assert after["edit_history"][0]["previous_inputs"]["wet_bulk"] \
        ["ring_mass_empty_g"] == 120.0
    print("  [ok] edit-audit append + overwrite works")

    # ---- Cleanup -------------------------------------------------------
    storage.delete_project_workspace(proj)
    print("\nBatch 7 Part A OK — proceed to Part B.")


if __name__ == "__main__":
    main()