"""
Moisture Content storage — where JSON files go, how they're named.

Each sample's MC record lives at:
    <project_workspace>/data-processing/moisture-content/<sample-label>.json

One file per sample. Editing overwrites after appending the previous
state to edit_history (done by the caller; this module is just I/O).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage


# Folder under data-processing/ where MC records live.
SUBFOLDER = "moisture-content"


def record_path(project: Project, sample_label: str) -> Path:
    """Absolute path where this sample's MC JSON lives."""
    return (
        _root_storage.project_path(project)
        / "data-processing"
        / SUBFOLDER
        / f"{sample_label}.json"
    )


def record_exists(project: Project, sample_label: str) -> bool:
    return record_path(project, sample_label).is_file()


def load_record(project: Project, sample_label: str) -> dict[str, Any] | None:
    """Read a sample's MC record. Returns None if missing.

    On read failure (corrupt file, permissions) we re-raise — silently
    returning None would look identical to "no data yet" and the user
    would think nothing is saved.
    """
    path = record_path(project, sample_label)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_record(
    project: Project,
    sample_label: str,
    record: dict[str, Any],
) -> Path:
    """Write (overwrite) a sample's MC record, atomically.

    The caller is responsible for having populated `record` fully —
    including appending to edit_history if this is an overwrite.
    We write to a temp file and rename so a crash mid-write leaves
    the previous file intact.
    """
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
    """Remove the MC record for a sample. Silent no-op if absent."""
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
    pulled_dry_bulk_density_source: str | None = None,
) -> dict[str, Any]:
    """Assemble a complete first-save record.

    Keeps assembly logic in one place so Part B's dialog and the
    verification script produce identical structures.
    """
    return {
        "sample_label": sample_label,
        "test": "moisture",
        "version": 1,
        "saved_at": saved_at,
        "technician": technician,
        "soil_type": soil_type,
        "balance_equipment_id": balance_equipment_id,
        "pulled_dry_bulk_density_source": pulled_dry_bulk_density_source,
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
) -> dict[str, Any]:
    """Mutate `record` in place to record an edit, then return it.

    Snapshots the previous inputs/results/technician/timestamp into
    edit_history, then overwrites the live fields with the new values.
    """
    snapshot = {
        "edited_at": edited_at,
        "edited_by": edited_by,
        "reason": reason,
        "previous_inputs": dict(record.get("inputs", {})),
        "previous_results": dict(record.get("results", {})),
        "previous_saved_at": record.get("saved_at"),
        "previous_technician": record.get("technician"),
    }
    record.setdefault("edit_history", []).append(snapshot)
    record["inputs"] = dict(new_inputs)
    record["results"] = dict(new_results)
    record["saved_at"] = edited_at
    record["technician"] = new_technician
    return record