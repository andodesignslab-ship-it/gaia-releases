"""
Batch 9-A smoke tests — pH (ASTM D4972).

Runs without any UI, database, or project workspace.
Execute from GAIA-dev/: python verify_batch9a.py
"""

import sys
import json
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


# ---------------------------------------------------------------------------
# 1. Imports
# ---------------------------------------------------------------------------
try:
    from gaia.tests.ph import protocol, calc, storage
    check("imports: protocol, calc, storage", True)
except Exception:
    print("  FAIL imports")
    traceback.print_exc()
    sys.exit(1)

# ---------------------------------------------------------------------------
# 2. protocol.py constants and guidance
# ---------------------------------------------------------------------------
check("protocol TEST_ID", protocol.TEST_ID == "ph")
check("protocol TEST_CODE", protocol.TEST_CODE == "pH")
check("protocol PH_METER_KIND", protocol.PH_METER_KIND == "ph_meter")
check("protocol MAX_REPLICATES", protocol.MAX_REPLICATES == 3)
check("protocol PH_DECIMALS", protocol.PH_DECIMALS == 2)

guidance = protocol.procedure_guidance()
check("guidance is list", isinstance(guidance, list))
check("guidance non-empty", len(guidance) > 0)
check("guidance has step 1", any("PREPARATION" in s for s in guidance))
check("guidance has calibration", any("CALIBRATION" in s for s in guidance))

# ---------------------------------------------------------------------------
# 3. calc.py — single water run, no CaCl₂
# ---------------------------------------------------------------------------
inputs_single = {
    "water_runs": [
        {"soil_mass_g": 10.0, "water_volume_ml": 10.0, "ph_reading": 6.82},
    ],
    "cacl2_enabled": False,
    "cacl2_runs": [],
}
r1 = calc.compute_ph(inputs_single)
check("single run: water avg == reading", r1.ph_water_avg == 6.82)
check("single run: 1 water run", len(r1.ph_water_runs) == 1)
check("single run: cacl2 runs None", r1.ph_cacl2_runs is None)
check("single run: cacl2 avg None", r1.ph_cacl2_avg is None)

# ---------------------------------------------------------------------------
# 4. calc.py — triplicate water, no CaCl₂
# ---------------------------------------------------------------------------
inputs_triple = {
    "water_runs": [
        {"soil_mass_g": 10.0, "water_volume_ml": 10.0, "ph_reading": 6.82},
        {"soil_mass_g": 10.0, "water_volume_ml": 10.0, "ph_reading": 6.79},
        {"soil_mass_g": 10.0, "water_volume_ml": 10.0, "ph_reading": 6.84},
    ],
    "cacl2_enabled": False,
    "cacl2_runs": [],
}
r2 = calc.compute_ph(inputs_triple)
expected_avg = round((6.82 + 6.79 + 6.84) / 3, 2)
check("triple run: water avg correct", r2.ph_water_avg == expected_avg,
      f"got {r2.ph_water_avg}, expected {expected_avg}")
check("triple run: 3 water runs", len(r2.ph_water_runs) == 3)
check("triple run: cacl2 None", r2.ph_cacl2_runs is None)

# ---------------------------------------------------------------------------
# 5. calc.py — duplicate water + duplicate CaCl₂
# ---------------------------------------------------------------------------
inputs_both = {
    "water_runs": [
        {"soil_mass_g": 10.0, "water_volume_ml": 10.0, "ph_reading": 6.82},
        {"soil_mass_g": 10.0, "water_volume_ml": 10.0, "ph_reading": 6.79},
    ],
    "cacl2_enabled": True,
    "cacl2_runs": [
        {"soil_mass_g": 10.0, "cacl2_volume_ml": 10.0, "ph_reading": 6.54},
        {"soil_mass_g": 10.0, "cacl2_volume_ml": 10.0, "ph_reading": 6.51},
    ],
}
r3 = calc.compute_ph(inputs_both)
expected_w_avg = round((6.82 + 6.79) / 2, 2)
expected_c_avg = round((6.54 + 6.51) / 2, 2)
check("both: water avg", r3.ph_water_avg == expected_w_avg,
      f"got {r3.ph_water_avg}, expected {expected_w_avg}")
check("both: cacl2 avg", r3.ph_cacl2_avg == expected_c_avg,
      f"got {r3.ph_cacl2_avg}, expected {expected_c_avg}")
check("both: 2 water runs", len(r3.ph_water_runs) == 2)
check("both: 2 cacl2 runs", r3.ph_cacl2_runs is not None and len(r3.ph_cacl2_runs) == 2)

# ---------------------------------------------------------------------------
# 6. calc.py — to_dict round-trips cleanly
# ---------------------------------------------------------------------------
d = r3.to_dict()
check("to_dict has ph_water_avg", "ph_water_avg" in d)
check("to_dict has ph_cacl2_avg", "ph_cacl2_avg" in d)
json_str = json.dumps(d)
check("to_dict is JSON-serialisable", isinstance(json_str, str))

# ---------------------------------------------------------------------------
# 7. calc.py — missing water_runs raises ValueError
# ---------------------------------------------------------------------------
try:
    calc.compute_ph({"water_runs": [], "cacl2_enabled": False})
    check("empty water_runs raises ValueError", False, "no exception raised")
except ValueError:
    check("empty water_runs raises ValueError", True)

# ---------------------------------------------------------------------------
# 8. storage.py — build_new_record structure
# ---------------------------------------------------------------------------
record = storage.build_new_record(
    sample_label="S-001",
    soil_type="mineral",
    inputs=inputs_both,
    results=r3.to_dict(),
    technician="Tech A",
    saved_at="2026-05-18T10:00:00",
    ph_meter_equipment_id="eq-abc",
)
check("record test_id", record["test_id"] == "ph")
check("record sample_label", record["sample_label"] == "S-001")
check("record has inputs", "inputs" in record)
check("record has results", "results" in record)
check("record edit_history empty", record["edit_history"] == [])
check("record ph_meter_equipment_id", record["ph_meter_equipment_id"] == "eq-abc")

# ---------------------------------------------------------------------------
# 9. storage.py — append_edit_snapshot
# ---------------------------------------------------------------------------
import copy
record2 = copy.deepcopy(record)
new_inputs = {**inputs_both, "notes": "corrected run 2"}
new_results = r3.to_dict()

storage.append_edit_snapshot(
    record2,
    new_inputs=new_inputs,
    new_results=new_results,
    new_technician="Tech B",
    edited_at="2026-05-18T11:00:00",
    edited_by="Lab Tech",
    reason="Corrected a mis-entry in run 2 water pH",
    new_ph_meter_equipment_id="eq-xyz",
)
check("edit_history has 1 entry", len(record2["edit_history"]) == 1)
check("edit snapshot has previous", "previous" in record2["edit_history"][0])
check("edit snapshot reason", record2["edit_history"][0]["reason"] == "Corrected a mis-entry in run 2 water pH")
check("live technician updated", record2["technician"] == "Tech B")
check("live ph_meter_id updated", record2["ph_meter_equipment_id"] == "eq-xyz")
check("snapshot preserves old technician", record2["edit_history"][0]["previous"]["technician"] == "Tech A")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
print()
print(f"{'='*50}")
print(f"  Batch 9-A results: {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print(f"  Failed: {', '.join(FAIL)}")
    sys.exit(1)
else:
    print("  All checks passed.")
