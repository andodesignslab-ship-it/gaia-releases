"""
Sieve Analysis — JSON record storage.

One file per sample:
  <workspace>/<project_slug>/data-processing/sieve_analysis/<sample_label>.json

Schema summary:
    record_id               str  (UUID)
    sample_label            str
    soil_type               str
    technician              str
    saved_at                str  (ISO-8601, e.g. "2026-06-15T19:30:00")
    sieve_set_equipment_id  str
    inputs:
        Md_g                float
        material_source     str  ("washed_hydrometer"|"separate_portion"|"standalone")
        linked_hydrometer_record_id  str | null
        sieves              [{opening_mm, mass_retained_g}]
        pan_g               float
        notes               str
    results:                (from SieveResult.to_dict())
    edit_history            list of snapshots
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage

SUBFOLDER = "sieve_analysis"


def _record_path(project: Project, sample_label: str) -> Path:
    return (
        _root_storage.project_path(project)
        / "data-processing"
        / SUBFOLDER
        / f"{sample_label}.json"
    )


def _draft_path(project: Project, sample_label: str) -> Path:
    return _record_path(project, sample_label).with_suffix(".draft.json")


def save_draft(project: Project, sample_label: str, data: dict[str, Any]) -> None:
    p = _draft_path(project, sample_label)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_draft(project: Project, sample_label: str) -> dict[str, Any] | None:
    p = _draft_path(project, sample_label)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear_draft(project: Project, sample_label: str) -> None:
    p = _draft_path(project, sample_label)
    if p.exists():
        p.unlink()


def load_record(project: Project, sample_label: str) -> dict[str, Any] | None:
    p = _record_path(project, sample_label)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save_record(project: Project, sample_label: str, record: dict[str, Any]) -> None:
    p = _record_path(project, sample_label)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")


def delete_record(project: Project, sample_label: str) -> None:
    p = _record_path(project, sample_label)
    if p.exists():
        p.unlink()


def record_exists(project: Project, sample_label: str) -> bool:
    return _record_path(project, sample_label).exists()


def build_new_record(
    sample_label: str,
    soil_type: str,
    inputs: dict[str, Any],
    results: dict[str, Any],
    technician: str,
    saved_at: str,
    sieve_set_equipment_id: str,
) -> dict[str, Any]:
    return {
        "record_id":              str(uuid.uuid4()),
        "sample_label":           sample_label,
        "soil_type":              soil_type,
        "technician":             technician,
        "saved_at":               saved_at,
        "sieve_set_equipment_id": sieve_set_equipment_id,
        "inputs":                 inputs,
        "results":                results,
        "edit_history":           [],
    }


def append_edit_snapshot(
    record: dict[str, Any],
    new_inputs: dict[str, Any],
    new_results: dict[str, Any],
    new_technician: str,
    edited_at: str,
    edited_by: str,
    reason: str,
    new_sieve_set_equipment_id: str,
) -> None:
    record.setdefault("edit_history", []).append({
        "edited_at":      edited_at,
        "edited_by":      edited_by,
        "reason":         reason,
        "before_inputs":  dict(record["inputs"]),
        "before_results": dict(record["results"]),
    })
    record["inputs"]                 = new_inputs
    record["results"]                = new_results
    record["technician"]             = new_technician
    record["sieve_set_equipment_id"] = new_sieve_set_equipment_id
