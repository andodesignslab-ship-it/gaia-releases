"""
Density storage — JSON I/O under <workspace>/data-processing/density/.

One file per sample: `<sample-label>.json`. Structure mirrors MC's
record, with a `sections_included` flag list so the PDF knows which
sections to render and partial saves round-trip cleanly.

Editing appends to `edit_history` — same audit pattern as MC.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage


SUBFOLDER = "density"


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
    balance_equipment_id: str = "",
    max_mold_equipment_id: str = "",
    min_mold_source: str = "",          # "" | "same_as_max" | "custom"
    sections_included: list[str] | None = None,
) -> dict[str, Any]:
    """Assemble a first-save record.

    `sections_included` lists which optional sections the user filled
    ("wet_bulk" is always included; the others are in this list only
    when the user toggled them on). The UI uses this for display
    decisions; the calc already tolerates missing sections.
    """
    return {
        "sample_label": sample_label,
        "test": "density",
        "version": 1,
        "saved_at": saved_at,
        "technician": technician,
        "soil_type": soil_type,
        "balance_equipment_id": balance_equipment_id,
        "max_mold_equipment_id": max_mold_equipment_id,
        "min_mold_source": min_mold_source,
        "sections_included": list(sections_included or ["wet_bulk"]),
        "inputs": dict(inputs),
        "results": dict(results),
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
    new_sections_included: list[str] | None = None,
    new_balance_equipment_id: str | None = None,
    new_max_mold_equipment_id: str | None = None,
    new_min_mold_source: str | None = None,
) -> dict[str, Any]:
    """Record edit before overwriting live fields. Mirrors MC's helper
    with the extra Density-specific fields appended to the snapshot."""
    snapshot = {
        "edited_at": edited_at,
        "edited_by": edited_by,
        "reason": reason,
        "previous_inputs": dict(record.get("inputs", {})),
        "previous_results": dict(record.get("results", {})),
        "previous_saved_at": record.get("saved_at"),
        "previous_technician": record.get("technician"),
        "previous_sections_included":
            list(record.get("sections_included", [])),
        "previous_balance_equipment_id":
            record.get("balance_equipment_id"),
        "previous_max_mold_equipment_id":
            record.get("max_mold_equipment_id"),
        "previous_min_mold_source":
            record.get("min_mold_source"),
    }
    record.setdefault("edit_history", []).append(snapshot)
    record["inputs"] = dict(new_inputs)
    record["results"] = dict(new_results)
    record["saved_at"] = edited_at
    record["technician"] = new_technician
    if new_sections_included is not None:
        record["sections_included"] = list(new_sections_included)
    if new_balance_equipment_id is not None:
        record["balance_equipment_id"] = new_balance_equipment_id
    if new_max_mold_equipment_id is not None:
        record["max_mold_equipment_id"] = new_max_mold_equipment_id
    if new_min_mold_source is not None:
        record["min_mold_source"] = new_min_mold_source
    return record