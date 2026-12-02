"""
Hydrometer storage — JSON I/O under <workspace>/data-processing/hydrometer/.

One file per sample: `<sample-label>.json`.  Editing appends to
`edit_history` — same audit pattern as MC, Density, SG, and pH.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage


SUBFOLDER = "hydrometer"
_LIVE_SUFFIX = ".live.json"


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


# ---------------------------------------------------------------------------
# Live session — crash-safe incremental save during active collection.
# Written on every reading entry (debounced); deleted on final Calculate&Save.
# On re-open, the dialog restores from this file so the technician can resume.
# ---------------------------------------------------------------------------

def live_session_path(project: Project, sample_label: str) -> Path:
    return (
        _root_storage.project_path(project)
        / "data-processing"
        / SUBFOLDER
        / f"{sample_label}{_LIVE_SUFFIX}"
    )


def live_session_exists(project: Project, sample_label: str) -> bool:
    return live_session_path(project, sample_label).is_file()


def load_live_session(project: Project, sample_label: str) -> dict[str, Any] | None:
    path = live_session_path(project, sample_label)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def save_live_session(
    project: Project, sample_label: str, session: dict[str, Any],
) -> Path:
    path = live_session_path(project, sample_label)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".live.json.tmp")
    tmp.write_text(
        json.dumps(session, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp.replace(path)
    return path


def delete_live_session(project: Project, sample_label: str) -> None:
    path = live_session_path(project, sample_label)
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
    hydrometer_equipment_id: str = "",
    sed_cylinder_equipment_id: str = "",
) -> dict[str, Any]:
    """Assemble a first-save record for a hydrometer session."""
    return {
        "test_id": "hydrometer",
        "sample_label": sample_label,
        "soil_type": soil_type,
        "technician": technician,
        "saved_at": saved_at,
        "hydrometer_equipment_id": hydrometer_equipment_id,
        "sed_cylinder_equipment_id": sed_cylinder_equipment_id,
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
    new_hydrometer_equipment_id: str | None = None,
    new_sed_cylinder_equipment_id: str | None = None,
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
            "hydrometer_equipment_id": record.get("hydrometer_equipment_id", ""),
            "sed_cylinder_equipment_id": record.get("sed_cylinder_equipment_id", ""),
            "inputs": record["inputs"],
            "results": record["results"],
        },
    }
    record["edit_history"].append(snapshot)

    record["technician"] = new_technician
    record["saved_at"] = edited_at
    record["inputs"] = new_inputs
    record["results"] = new_results
    if new_hydrometer_equipment_id is not None:
        record["hydrometer_equipment_id"] = new_hydrometer_equipment_id
    if new_sed_cylinder_equipment_id is not None:
        record["sed_cylinder_equipment_id"] = new_sed_cylinder_equipment_id

    return record
