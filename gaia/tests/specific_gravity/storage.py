"""
Specific Gravity storage — JSON I/O under
    <workspace>/data-processing/specific-gravity/<sample-label>.json

Replaces the Batch 7 stub that returned None for everything. Density's
ρ_d,tmax pull now lights up: when an SG record exists for a sample,
Density reads its `gs_at_20c_reported` field automatically.

Schema matches MC/Density patterns: one file per sample, full record
with edit_history for audit.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage


SUBFOLDER = "specific-gravity"


def record_path(project: Project, sample_label: str) -> Path:
    return (
        _root_storage.project_path(project)
        / "data-processing"
        / SUBFOLDER
        / f"{sample_label}.json"
    )


def record_exists(project: Project, sample_label: str) -> bool:
    return record_path(project, sample_label).is_file()


def load_record(project: Project, sample_label: str) -> dict[str, Any] | None:
    """Read a sample's SG record. Returns None if missing.

    This is the function Density's data-entry calls to pull Gs. The
    Density module unconditionally checks for `results.specific_gravity`
    in the record (legacy schema name we kept in the stub), but the
    real schema stores Gs at `results.gs_at_20c_reported`. Both keys
    are populated on save for compatibility.
    """
    path = record_path(project, sample_label)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_record(
    project: Project, sample_label: str, record: dict[str, Any],
) -> Path:
    path = record_path(project, sample_label)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(record, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp.replace(path)
    return path


def delete_record(project: Project, sample_label: str) -> None:
    path = record_path(project, sample_label)
    if path.is_file():
        path.unlink()


def build_new_record(
    *,
    sample_label: str,
    soil_type: str,
    inputs: dict[str, Any],
    results: dict[str, Any],
    technician: str,
    saved_at: str,
    balance_equipment_id: str = "",
) -> dict[str, Any]:
    """Assemble a first-save record.

    `results` is the dict returned by SpecificGravityResult.to_dict().
    We *additionally* mirror `gs_at_20c_reported` to a `specific_gravity`
    key inside results, which is the legacy key Density looks up. This
    keeps Density's lookup code unchanged across the stub → real
    transition.
    """
    enriched_results = dict(results)
    # Density's lookup expects results.specific_gravity. The "reported"
    # Gs (mean of valid runs) is the value used for downstream calcs.
    enriched_results["specific_gravity"] = results.get("gs_at_20c_reported")

    return {
        "sample_label": sample_label,
        "test": "specific_gravity",
        "version": 1,
        "saved_at": saved_at,
        "technician": technician,
        "soil_type": soil_type,
        "balance_equipment_id": balance_equipment_id,
        "inputs": dict(inputs),
        "results": enriched_results,
        "edit_history": [],
    }


def append_edit_snapshot(
    record: dict[str, Any],
    *,
    new_inputs: dict[str, Any],
    new_results: dict[str, Any],
    new_technician: str,
    edited_at: str,
    edited_by: str,
    reason: str,
    new_balance_equipment_id: str | None = None,
) -> dict[str, Any]:
    """Record edit before overwriting live fields. Mirrors MC/Density."""
    snapshot = {
        "edited_at": edited_at,
        "edited_by": edited_by,
        "reason": reason,
        "previous_inputs": dict(record.get("inputs", {})),
        "previous_results": dict(record.get("results", {})),
        "previous_saved_at": record.get("saved_at"),
        "previous_technician": record.get("technician"),
        "previous_balance_equipment_id":
            record.get("balance_equipment_id"),
    }
    record.setdefault("edit_history", []).append(snapshot)

    enriched_results = dict(new_results)
    enriched_results["specific_gravity"] = new_results.get(
        "gs_at_20c_reported"
    )

    record["inputs"] = dict(new_inputs)
    record["results"] = enriched_results
    record["saved_at"] = edited_at
    record["technician"] = new_technician
    if new_balance_equipment_id is not None:
        record["balance_equipment_id"] = new_balance_equipment_id
    return record