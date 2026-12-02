"""
pH storage — JSON I/O under <workspace>/data-processing/ph/.

One file per sample: `<sample-label>.json`.  Editing appends to
`edit_history` — same audit pattern as MC, Density, and SG.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage


SUBFOLDER = "ph"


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
    ph_meter_equipment_id: str = "",
) -> dict[str, Any]:
    """Assemble a first-save record for a pH session."""
    return {
        "test_id": "ph",
        "sample_label": sample_label,
        "soil_type": soil_type,
        "technician": technician,
        "saved_at": saved_at,
        "ph_meter_equipment_id": ph_meter_equipment_id,
        "inputs": inputs,
        "results": results,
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
    new_ph_meter_equipment_id: str | None = None,
) -> dict[str, Any]:
    """Snapshot the current live fields into edit_history, then overwrite them.

    Returns the mutated record (also mutates in-place).
    """
    snapshot = {
        "edited_at": edited_at,
        "edited_by": edited_by,
        "reason": reason,
        "previous": {
            "technician": record["technician"],
            "saved_at": record["saved_at"],
            "ph_meter_equipment_id": record.get("ph_meter_equipment_id", ""),
            "inputs": record["inputs"],
            "results": record["results"],
        },
    }
    record["edit_history"].append(snapshot)

    record["technician"] = new_technician
    record["saved_at"] = edited_at
    record["inputs"] = new_inputs
    record["results"] = new_results
    if new_ph_meter_equipment_id is not None:
        record["ph_meter_equipment_id"] = new_ph_meter_equipment_id

    return record
