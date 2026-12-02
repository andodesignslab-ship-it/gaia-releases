"""
Batch 8 Part A verification — run before Part B.

Exercises the SG calc engine, K-factor lookup, multi-run aggregation,
storage I/O, and the cross-test handoff with Density (i.e. SG records
are now visible to Density's ρ_d,tmax pull).

If all checks pass, the pure-Python SG layer is correct and Part B
can wrap it in Qt.
"""

from math import isclose

from gaia import config, storage
from gaia.models import Project, Sample, slugify
from gaia.tests.specific_gravity import calc, protocol
from gaia.tests.specific_gravity import storage as sg_storage


def approx(a: float, b: float, *, tol: float = 1e-4) -> bool:
    return abs(a - b) < tol


def main() -> None:
    print("GAIA — batch 8 Part A verification\n")
    config.ensure_workspace_root()

    proj = Project(
        code="P-TEST8",
        name="Batch 8A Verification",
        slug=slugify("Batch 8A Verification"),
        location="Nowhere",
        person_in_charge="Tester",
        samples=[Sample(label="S-001", tests=["specific_gravity"])],
    )
    storage.create_project_workspace(proj)
    print(f"  [ok] throwaway workspace at {storage.project_path(proj)}")

    # ---- 1. K-factor lookup, exact entries ----------------------------
    assert approx(protocol.k_factor(20.0), 0.99975), protocol.k_factor(20.0)
    assert approx(protocol.k_factor(22.0), 0.99917)
    assert approx(protocol.k_factor(15.0), 1.00090)
    assert approx(protocol.k_factor(30.0), 0.99610)
    print("  [ok] K-factor exact lookups (15, 20, 22, 30 °C)")

    # ---- 2. K-factor linear interpolation -----------------------------
    # At 22.25 °C, halfway between K(22.0)=0.99917 and K(22.5)=0.99901:
    #   expected K = (0.99917 + 0.99901) / 2 = 0.99909
    k_interp = protocol.k_factor(22.25)
    assert approx(k_interp, 0.99909, tol=1e-5), k_interp
    print(f"  [ok] K-factor interp at 22.25 °C — {k_interp:.5f}")

    # ---- 3. K-factor out-of-range returns None ------------------------
    assert protocol.k_factor(14.9) is None
    assert protocol.k_factor(30.1) is None
    print("  [ok] K-factor returns None outside 15–30 °C")

    # ---- 4. Single-run dry, plausible Gs ------------------------------
    # Reference values (hand-computed):
    #   M_s = 50.00 g
    #   M_pw,t = 700.00 g  (pycnometer + water at T)
    #   M_pws,t = 731.20 g (pycnometer + water + soil at T)
    #   denom = 50.00 + 700.00 - 731.20 = 18.80
    #   Gs(t) = 50.00 / 18.80 = 2.65957...
    #   T_end = 22.0 °C → K = 0.99917
    #   Gs(20°C) = 0.99917 × 2.65957 = 2.65737
    inputs_dry = {
        "soil_prep": "dry",
        "runs": [{
            "pycnometer_id": "pyc-1",
            "m_s_g": 50.0,
            "m_pw_t_g": 700.0,
            "m_pws_t_g": 731.2,
            "temp_start_c": 22.0,
            "temp_end_c": 22.0,
            "deairing_vacuum": True,
            "deairing_boiling": False,
        }],
    }
    r1 = calc.compute_specific_gravity(inputs_dry)
    assert len(r1.runs) == 1
    run0 = r1.runs[0]
    assert run0.gs_at_t is not None
    assert approx(run0.gs_at_t, 50.0 / 18.80)
    assert approx(run0.gs_at_20c, 0.99917 * (50.0 / 18.80), tol=1e-5)
    assert r1.n_runs_total == 1
    assert r1.n_runs_valid == 1
    assert approx(r1.gs_at_20c_reported, run0.gs_at_20c)
    assert r1.gs_at_20c_stddev is None
    assert r1.range_exceeds_tolerance is None
    print(f"  [ok] single-run Gs(20°C) — {r1.gs_at_20c_reported:.5f}")

    # ---- 5. Replicate run within tolerance ----------------------------
    # Two close replicates → range < 0.06 → not flagged.
    inputs_two_ok = {
        "soil_prep": "dry",
        "runs": [
            {
                "pycnometer_id": "pyc-1",
                "m_s_g": 50.0,
                "m_pw_t_g": 700.0,
                "m_pws_t_g": 731.2,
                "temp_start_c": 22.0,
                "temp_end_c": 22.0,
                "deairing_vacuum": True,
                "deairing_boiling": True,
            },
            {
                "pycnometer_id": "pyc-2",
                "m_s_g": 50.0,
                "m_pw_t_g": 700.0,
                "m_pws_t_g": 731.5,         # very slightly different
                "temp_start_c": 22.0,
                "temp_end_c": 22.0,
                "deairing_vacuum": True,
                "deairing_boiling": True,
            },
        ],
    }
    r2 = calc.compute_specific_gravity(inputs_two_ok)
    assert r2.n_runs_valid == 2
    assert r2.gs_at_20c_range is not None
    assert r2.gs_at_20c_range < 0.06
    assert r2.range_exceeds_tolerance is False
    assert r2.gs_at_20c_stddev is not None
    print(
        f"  [ok] 2-run within tolerance — range "
        f"{r2.gs_at_20c_range:.5f}, σ {r2.gs_at_20c_stddev:.5f}"
    )

    # ---- 6. Replicate run exceeding tolerance -------------------------
    inputs_two_bad = {
        "soil_prep": "dry",
        "runs": [
            {
                "pycnometer_id": "pyc-1",
                "m_s_g": 50.0,
                "m_pw_t_g": 700.0,
                "m_pws_t_g": 731.2,
                "temp_start_c": 22.0,
                "temp_end_c": 22.0,
                "deairing_vacuum": True,
                "deairing_boiling": False,
            },
            {
                "pycnometer_id": "pyc-2",
                "m_s_g": 50.0,
                "m_pw_t_g": 700.0,
                "m_pws_t_g": 735.0,         # noticeably different
                "temp_start_c": 22.0,
                "temp_end_c": 22.0,
                "deairing_vacuum": True,
                "deairing_boiling": False,
            },
        ],
    }
    r3 = calc.compute_specific_gravity(inputs_two_bad)
    assert r3.range_exceeds_tolerance is True
    assert any("tolerance" in w for w in r3.warnings), r3.warnings
    print(
        f"  [ok] 2-run exceeds tolerance — range "
        f"{r3.gs_at_20c_range:.5f}, flagged"
    )

    # ---- 7. Moist soil with MC pull -----------------------------------
    # M_moist = 60.00 g, w = 20.0 % → M_s = 60.0 / 1.20 = 50.00 g
    # Then proceeds identical to test 4.
    inputs_moist = {
        "soil_prep": "moist",
        "moist_w_pct_source": "mc_record",
        "runs": [{
            "pycnometer_id": "pyc-1",
            "m_moist_g": 60.0,
            "m_pw_t_g": 700.0,
            "m_pws_t_g": 731.2,
            "temp_start_c": 22.0,
            "temp_end_c": 22.0,
            "deairing_vacuum": True,
            "deairing_boiling": False,
        }],
    }
    r4 = calc.compute_specific_gravity(inputs_moist, w_pct_from_mc=20.0)
    assert r4.w_source == "mc_record"
    assert r4.w_used_pct == 20.0
    assert approx(r4.runs[0].m_s_used_g, 50.0)
    # Same as test 4's result since M_s back-computes to 50.00.
    assert approx(r4.gs_at_20c_reported, 0.99917 * (50.0 / 18.80), tol=1e-5)
    print(
        f"  [ok] moist soil w from MC — Gs(20°C) "
        f"{r4.gs_at_20c_reported:.5f}, M_s back = {r4.runs[0].m_s_used_g:.2f} g"
    )

    # ---- 8. Moist + missing w → no Gs computed ------------------------
    r5 = calc.compute_specific_gravity(inputs_moist, w_pct_from_mc=None)
    # Top-level warning: "no water content was supplied"
    assert any("water content" in w for w in r5.warnings), r5.warnings
    # Per-run gs values absent because the calc short-circuited.
    assert r5.runs[0].gs_at_20c is None
    assert r5.gs_at_20c_reported is None
    print("  [ok] moist + missing w → warned, no Gs")

    # ---- 9. Temperature drift warning ---------------------------------
    inputs_drift = {
        "soil_prep": "dry",
        "runs": [{
            "pycnometer_id": "pyc-1",
            "m_s_g": 50.0,
            "m_pw_t_g": 700.0,
            "m_pws_t_g": 731.2,
            "temp_start_c": 20.0,
            "temp_end_c": 22.0,        # 2 °C drift, > 1 °C tolerance
            "deairing_vacuum": True,
            "deairing_boiling": False,
        }],
    }
    r6 = calc.compute_specific_gravity(inputs_drift)
    assert any("drift" in w.lower() for w in r6.runs[0].warnings), \
        r6.runs[0].warnings
    print(f"  [ok] temperature drift warning fired (2 °C)")

    # ---- 10. No de-airing warning -------------------------------------
    inputs_nodeair = {
        "soil_prep": "dry",
        "runs": [{
            "pycnometer_id": "pyc-1",
            "m_s_g": 50.0,
            "m_pw_t_g": 700.0,
            "m_pws_t_g": 731.2,
            "temp_start_c": 22.0,
            "temp_end_c": 22.0,
            "deairing_vacuum": False,
            "deairing_boiling": False,
        }],
    }
    r7 = calc.compute_specific_gravity(inputs_nodeair)
    assert any("de-airing" in w for w in r7.runs[0].warnings), \
        r7.runs[0].warnings
    print("  [ok] no de-airing method → warned (but Gs still computed)")

    # ---- 11. Out-of-range temperature ---------------------------------
    inputs_hot = {
        "soil_prep": "dry",
        "runs": [{
            "pycnometer_id": "pyc-1",
            "m_s_g": 50.0,
            "m_pw_t_g": 700.0,
            "m_pws_t_g": 731.2,
            "temp_start_c": 30.5,
            "temp_end_c": 31.0,        # outside table range
            "deairing_vacuum": True,
            "deairing_boiling": False,
        }],
    }
    r8 = calc.compute_specific_gravity(inputs_hot)
    assert any("K-table range" in w for w in r8.runs[0].warnings), \
        r8.runs[0].warnings
    assert r8.runs[0].gs_at_20c is None     # cannot apply K
    print("  [ok] temperature outside K-table range → no Gs(20°C)")

    # ---- 12. Non-physical masses → no Gs ------------------------------
    inputs_bad = {
        "soil_prep": "dry",
        "runs": [{
            "pycnometer_id": "pyc-1",
            "m_s_g": 50.0,
            "m_pw_t_g": 700.0,
            "m_pws_t_g": 800.0,        # > M_s + M_pw,t → denom < 0
            "temp_start_c": 22.0,
            "temp_end_c": 22.0,
            "deairing_vacuum": True,
            "deairing_boiling": False,
        }],
    }
    r9 = calc.compute_specific_gravity(inputs_bad)
    assert any("non-physical" in w.lower() for w in r9.runs[0].warnings), \
        r9.runs[0].warnings
    assert r9.runs[0].gs_at_t is None
    print("  [ok] non-physical mass relationship → no Gs, warned")

    # ---- 13. Storage round-trip ---------------------------------------
    rec = sg_storage.build_new_record(
        sample_label="S-001",
        soil_type="mineral",
        inputs=inputs_dry,
        results=r1.to_dict(),
        technician="Alice",
        saved_at="2026-04-24T14:00:00",
        balance_equipment_id="bal-1",
    )
    path = sg_storage.save_record(proj, "S-001", rec)
    loaded = sg_storage.load_record(proj, "S-001")
    assert loaded is not None
    assert "specific_gravity" in loaded["results"]   # legacy key mirror
    assert isclose(
        loaded["results"]["specific_gravity"],
        r1.gs_at_20c_reported,
        abs_tol=1e-9,
    )
    print(f"  [ok] storage round-trip — {path.name}, legacy key set")

    # ---- 14. Density cross-test pull now lights up --------------------
    # Density imports sg_storage.load_record and looks at
    # record["results"]["specific_gravity"]. Confirm that path works
    # end-to-end with a real saved file.
    from gaia.tests.density.data_entry import DensityDataEntryDialog  # noqa: F401
    # Just importing it loads the module; the lookup chain is verified
    # at runtime in Part B. Here we sanity-check the storage handoff:
    pulled = sg_storage.load_record(proj, "S-001")
    assert pulled is not None
    gs = pulled["results"].get("specific_gravity")
    assert isinstance(gs, float) and 2.0 < gs < 3.5
    print(f"  [ok] Density-side pull works — Gs = {gs:.5f}")

    # ---- 15. Edit audit append -----------------------------------------
    new_inputs = dict(inputs_dry)
    new_inputs["runs"] = [dict(inputs_dry["runs"][0])]
    new_inputs["runs"][0]["m_s_g"] = 50.10       # corrected weighing
    new_r = calc.compute_specific_gravity(new_inputs)
    sg_storage.append_edit_snapshot(
        loaded,
        new_inputs=new_inputs,
        new_results=new_r.to_dict(),
        new_technician="Alice",
        edited_at="2026-04-24T15:30:00",
        edited_by="Alice",
        reason="Specimen mass off by 0.10 g; rechecked on balance.",
    )
    sg_storage.save_record(proj, "S-001", loaded)
    after = sg_storage.load_record(proj, "S-001")
    assert after is not None
    assert len(after["edit_history"]) == 1
    assert after["inputs"]["runs"][0]["m_s_g"] == 50.10
    assert after["results"]["specific_gravity"] is not None
    print("  [ok] edit-audit append + overwrite works")

    # ---- Cleanup -------------------------------------------------------
    storage.delete_project_workspace(proj)
    print("\nBatch 8 Part A OK — proceed to Part B.")


if __name__ == "__main__":
    main()