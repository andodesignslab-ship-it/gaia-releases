"""
Batch 10-A smoke tests — Hydrometer (ASTM D7928).

Runs without any UI, database, or project workspace.
Execute from GAIA-dev/: python verify_batch10a.py
"""

import sys
import json
import math
import copy
import traceback

PASS = []
FAIL = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(label)
        print(f"  OK  {label}")
    else:
        FAIL.append(label)
        print(f"  FAIL {label}" + (f"  — {detail}" if detail else ""))


def near(a: float, b: float, tol: float = 1e-4) -> bool:
    return abs(a - b) <= tol


# ---------------------------------------------------------------------------
# 1. Imports
# ---------------------------------------------------------------------------
try:
    from gaia.tests.hydrometer import protocol, calc, storage
    check("imports: protocol, calc, storage", True)
except Exception:
    print("  FAIL imports")
    traceback.print_exc()
    sys.exit(1)

# ---------------------------------------------------------------------------
# 2. protocol.py constants
# ---------------------------------------------------------------------------
check("protocol TEST_ID", protocol.TEST_ID == "hydrometer")
check("protocol TEST_CODE", protocol.TEST_CODE == "Hydrometer")
check("protocol HYDROMETER_KIND", protocol.HYDROMETER_KIND == "hydrometer")
check("protocol SED_CYLINDER_KIND", protocol.SED_CYLINDER_KIND == "sed_cylinder")
check("protocol READING_TIMES_MIN length", len(protocol.READING_TIMES_MIN) == 8)
check("protocol READING_TIMES_MIN values",
      protocol.READING_TIMES_MIN == [1, 2, 4, 15, 30, 60, 240, 1440])
check("protocol VSP_CM3", protocol.VSP_CM3 == 1000.0)
check("protocol DISPERSANT_MASS_G", protocol.DISPERSANT_MASS_G == 5.0)
check("protocol MU_G_CM_S", protocol.MU_G_CM_S == 0.0100)
check("protocol RHO_W_G_CM3", protocol.RHO_W_G_CM3 == 0.99821)
check("protocol G_CM_S2", protocol.G_CM_S2 == 980.7)
check("protocol R1_151H", protocol.R1_151H == 1.000)
check("protocol R2_151H", protocol.R2_151H == 1.060)
check("protocol R1_152H", protocol.R1_152H == 0.0)
check("protocol R2_152H", protocol.R2_152H == 60.0)
check("protocol USDA_CLAY_MAX_MM", protocol.USDA_CLAY_MAX_MM == 0.002)
check("protocol USDA_SILT_MAX_MM", protocol.USDA_SILT_MAX_MM == 0.050)

guidance = protocol.procedure_guidance()
check("guidance is list", isinstance(guidance, list))
check("guidance non-empty", len(guidance) > 0)
check("guidance has PREPARATION", any("PREPARATION" in s for s in guidance))
check("guidance has MIXING", any("MIXING" in s for s in guidance))
check("guidance has READINGS", any("READINGS" in s for s in guidance))

# ---------------------------------------------------------------------------
# 3. calc: 151H — single reading, hand-verified values
#
# Setup:
#   A=1.0001, Vhb=67.0, Hr1=14.0, Hr2=5.0, Cm=0.001, r1=1.000, r2=1.060
#   Ac=27.8, Gs=2.70, Md=50.0 g
#   Reading: tm=60 min, Tm=20.0°C, rm=1.020
#
# Expected (computed by hand):
#   rd_m = 1.0001 - 7.784e-6*20 - 4.959e-6*400 = 0.99796072
#   Nm   = (2.7/1.7) * 20 * 0.99821 * (1.020-0.99796072) * 100  ≈ 69.9 %
#   Hm   = 5.0 + (9.0/0.060)*(1.060-1.020+0.001) - 67/(2*27.8)  ≈ 9.945 cm
#   Dm   = sqrt(18*0.01/(0.99821*980.7*1.7)*9.945/3600)*10       ≈ 0.0055 mm
# ---------------------------------------------------------------------------
h_params_151 = {
    "type": "151H",
    "Vhb_cm3": 67.0,
    "Hr1_cm": 14.0,
    "Hr2_cm": 5.0,
    "Cm": 0.001,
    "A_constant": 1.0001,
}
sc_params = {"Ac_cm2": 27.8}
inputs_151_single = {
    "Md_g": 50.0,
    "Md_method": "wc_companion",
    "Gs": 2.70,
    "Gs_source": "sg_record",
    "readings": [
        {"time_min": 60.0, "temperature_c": 20.0, "r_reading": 1.020},
    ],
    "notes": "",
}

r151 = calc.compute_hydrometer(inputs_151_single, h_params_151, sc_params)

check("151H type", r151.hydrometer_type == "151H")
check("151H Md_g", r151.Md_g == 50.0)
check("151H Gs", r151.Gs == 2.70)
check("151H 1 reading", len(r151.readings) == 1)

rr = r151.readings[0]
check("151H rd_m ~0.99796",
      near(rr.rd_m, 0.99796, tol=0.0001),
      f"got {rr.rd_m}")
check("151H Nm_pct in [60, 80]",
      60.0 <= rr.Nm_pct <= 80.0,
      f"got {rr.Nm_pct}")
check("151H Hm_cm ~9.9",
      near(rr.Hm_cm, 9.945, tol=0.05),
      f"got {rr.Hm_cm}")
check("151H Dm_mm positive",
      rr.Dm_mm > 0,
      f"got {rr.Dm_mm}")
check("151H Dm_mm fine range (< 0.05 mm)",
      rr.Dm_mm < 0.05,
      f"got {rr.Dm_mm}")

# ---------------------------------------------------------------------------
# 4. calc: 152H — single reading, hand-verified values
#
# Setup:
#   B=3.5, Vhb=67.0, Hr1=14.0, Hr2=5.0, Cm=0.5, r1=0, r2=60
#   Ac=27.8, Gs=2.70, Md=50.0 g
#   Reading: tm=60 min, Tm=20.0°C, rm=22.0
#
# Expected:
#   rd_m = 3.5 - 1.248e-2*20 - 7.950e-3*400 = 3.5 - 0.2496 - 3.18 = 0.0704
#   Nm   = 0.6226*(2.7/1.7)*20*(22.0-0.0704)*0.1  ≈ 43.4 %
#   Hm   = 5.0 + (9.0/60)*(60-22+0.5) - 67/55.6   ≈ 9.57 cm
# ---------------------------------------------------------------------------
h_params_152 = {
    "type": "152H",
    "Vhb_cm3": 67.0,
    "Hr1_cm": 14.0,
    "Hr2_cm": 5.0,
    "Cm": 0.5,
    "B_constant": 3.5,
}
inputs_152_single = {
    "Md_g": 50.0,
    "Md_method": "wc_companion",
    "Gs": 2.70,
    "Gs_source": "sg_record",
    "readings": [
        {"time_min": 60.0, "temperature_c": 20.0, "r_reading": 22.0},
    ],
    "notes": "",
}

r152 = calc.compute_hydrometer(inputs_152_single, h_params_152, sc_params)

check("152H type", r152.hydrometer_type == "152H")
rr2 = r152.readings[0]
check("152H rd_m ~0.0704",
      near(rr2.rd_m, 0.0704, tol=0.001),
      f"got {rr2.rd_m}")
check("152H Nm_pct in [30, 60]",
      30.0 <= rr2.Nm_pct <= 60.0,
      f"got {rr2.Nm_pct}")
check("152H Hm_cm ~9.6",
      near(rr2.Hm_cm, 9.57, tol=0.1),
      f"got {rr2.Hm_cm}")
check("152H Dm_mm positive and fine",
      0 < rr2.Dm_mm < 0.05,
      f"got {rr2.Dm_mm}")

# ---------------------------------------------------------------------------
# 5. calc: readings sorted by time even if entered out of order
# ---------------------------------------------------------------------------
inputs_unordered = {
    "Md_g": 50.0,
    "Md_method": "manual",
    "Gs": 2.70,
    "Gs_source": "manual",
    "readings": [
        {"time_min": 60.0, "temperature_c": 20.0, "r_reading": 1.018},
        {"time_min": 1.0, "temperature_c": 20.0, "r_reading": 1.025},
        {"time_min": 15.0, "temperature_c": 20.0, "r_reading": 1.021},
    ],
    "notes": "",
}
r_sorted = calc.compute_hydrometer(inputs_unordered, h_params_151, sc_params)
times = [r.time_min for r in r_sorted.readings]
check("readings sorted ascending by time",
      times == sorted(times),
      f"got {times}")

# ---------------------------------------------------------------------------
# 6. calc: empty readings raises ValueError
# ---------------------------------------------------------------------------
try:
    calc.compute_hydrometer(
        {"Md_g": 50.0, "Gs": 2.70, "readings": []},
        h_params_151, sc_params,
    )
    check("empty readings raises ValueError", False, "no exception raised")
except ValueError:
    check("empty readings raises ValueError", True)

# ---------------------------------------------------------------------------
# 7. calc: invalid hydrometer type raises ValueError
# ---------------------------------------------------------------------------
bad_params = {**h_params_151, "type": "999H"}
try:
    calc.compute_hydrometer(
        {**inputs_151_single, "readings": [{"time_min": 1, "temperature_c": 20, "r_reading": 1.020}]},
        bad_params, sc_params,
    )
    check("invalid type raises ValueError", False, "no exception raised")
except ValueError:
    check("invalid type raises ValueError", True)

# ---------------------------------------------------------------------------
# 8. calc: to_dict round-trips cleanly
# ---------------------------------------------------------------------------
d = r151.to_dict()
check("to_dict has hydrometer_type", "hydrometer_type" in d)
check("to_dict has readings list", isinstance(d.get("readings"), list))
check("to_dict has pct_clay key", "pct_clay" in d)
check("to_dict has usda_class key", "usda_class" in d)
json_str = json.dumps(d)
check("to_dict is JSON-serialisable", isinstance(json_str, str))

# ---------------------------------------------------------------------------
# 9. calc: USDA classification
# ---------------------------------------------------------------------------
check("usda clay (45,30,25)",
      calc.usda_classify(45.0, 30.0, 25.0) == "Clay")
check("usda silty clay (42,45,13)",
      calc.usda_classify(42.0, 45.0, 13.0) == "Silty Clay")
check("usda sandy clay (37,10,53)",
      calc.usda_classify(37.0, 10.0, 53.0) == "Sandy Clay")
check("usda silty clay loam (30,45,25)",
      calc.usda_classify(30.0, 45.0, 25.0) == "Silty Clay Loam")
check("usda clay loam (30,25,45)",
      calc.usda_classify(30.0, 25.0, 45.0) == "Clay Loam")
check("usda sandy clay loam (25,10,65)",
      calc.usda_classify(25.0, 10.0, 65.0) == "Sandy Clay Loam")
check("usda silt (5,90,5)",
      calc.usda_classify(5.0, 90.0, 5.0) == "Silt")
check("usda silt loam (15,65,20)",
      calc.usda_classify(15.0, 65.0, 20.0) == "Silt Loam")
check("usda loam (15,40,45)",
      calc.usda_classify(15.0, 40.0, 45.0) == "Loam")
check("usda sandy loam (10,20,70)",
      calc.usda_classify(10.0, 20.0, 70.0) == "Sandy Loam")
check("usda loamy sand (5,10,85)",
      calc.usda_classify(5.0, 10.0, 85.0) == "Loamy Sand")
check("usda sand (3,5,92)",
      calc.usda_classify(3.0, 5.0, 92.0) == "Sand")
check("usda None when inputs None",
      calc.usda_classify(None, 30.0, 40.0) is None)

# ---------------------------------------------------------------------------
# 10. storage: build_new_record structure
# ---------------------------------------------------------------------------
sample_inputs = {
    "Md_g": 50.0, "Md_method": "wc_companion",
    "Gs": 2.70, "Gs_source": "sg_record",
    "readings": [{"time_min": 60.0, "temperature_c": 20.0, "r_reading": 1.020}],
    "notes": "test note",
}
record = storage.build_new_record(
    sample_label="S-002",
    soil_type="mineral",
    inputs=sample_inputs,
    results=r151.to_dict(),
    technician="Tech A",
    saved_at="2026-05-18T10:00:00",
    hydrometer_equipment_id="eq-hyd-001",
    sed_cylinder_equipment_id="eq-cyl-001",
)
check("record test_id", record["test_id"] == "hydrometer")
check("record sample_label", record["sample_label"] == "S-002")
check("record has inputs", "inputs" in record)
check("record has results", "results" in record)
check("record edit_history empty", record["edit_history"] == [])
check("record hydrometer_equipment_id", record["hydrometer_equipment_id"] == "eq-hyd-001")
check("record sed_cylinder_equipment_id", record["sed_cylinder_equipment_id"] == "eq-cyl-001")

# ---------------------------------------------------------------------------
# 11. storage: append_edit_snapshot
# ---------------------------------------------------------------------------
record2 = copy.deepcopy(record)
new_inputs = {**sample_inputs, "notes": "corrected reading at t=60 min"}
storage.append_edit_snapshot(
    record2,
    new_inputs=new_inputs,
    new_results=r151.to_dict(),
    new_technician="Tech B",
    edited_at="2026-05-18T11:00:00",
    edited_by="Lab Tech",
    reason="Corrected hydrometer reading at 60-min mark",
    new_hydrometer_equipment_id="eq-hyd-002",
)
check("edit_history has 1 entry", len(record2["edit_history"]) == 1)
check("edit snapshot has previous", "previous" in record2["edit_history"][0])
check("edit snapshot reason",
      record2["edit_history"][0]["reason"] == "Corrected hydrometer reading at 60-min mark")
check("live technician updated", record2["technician"] == "Tech B")
check("live hydrometer_id updated", record2["hydrometer_equipment_id"] == "eq-hyd-002")
check("snapshot preserves old technician",
      record2["edit_history"][0]["previous"]["technician"] == "Tech A")
check("snapshot preserves old hydrometer_id",
      record2["edit_history"][0]["previous"]["hydrometer_equipment_id"] == "eq-hyd-001")
check("sed_cylinder_id unchanged (not passed)",
      record2["sed_cylinder_equipment_id"] == "eq-cyl-001")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
print()
print(f"{'='*50}")
print(f"  Batch 10-A results: {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print(f"  Failed: {', '.join(FAIL)}")
    sys.exit(1)
else:
    print("  All checks passed.")
