"""
Laser PSA — JSON record I/O.

Record stored at:
  <workspace>/projects/<project_id>/laser_psa__<sample_label>.json

Schema (synthetic values):
{
  "test_id":      "laser_psa",
  "sample_label": "S-001",
  "technician":   "Tech A",
  "saved_at":     "2026-06-11T10:00:00",
  "inputs": {
    "files": [
      {"filename": "BZ-C3_run1.csv", "content": "<raw CSV text>"}
    ],
    "notes": ""
  },
  "results": {
    "channels":   [[0.375, 0.066], ...],
    "cumulative": [[0.375, 0.0],   ...],
    "d_values":   {"3": null, "10": 12.3, "50": 45.6, ...},
    "cu": 9.4,  "cc": 1.1,  "sorting": 18.2,
    "pct_clay": 2.5,  "pct_silt": 35.0,  "pct_sand": 62.5,
    "porosity": 0.42,  "void_ratio": 0.724,
    "k_kozeny_carman_cm_s": 1.2e-4,
    "k_hazen_m_s":          5.3e-5,
    "k_terzaghi_cm_s":      8.1e-4,
    "rho_d_used": 1.55,
    "gs_used":    2.68,
    "warnings": []
  },
  "edit_history": []
}
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ...models import Project
from ... import storage as _root_storage

TEST_ID = "laser_psa"
_PREFIX = "laser_psa__"


def record_path(project: Project, sample_label: str) -> Path:
    return _root_storage.project_path(project) / f"{_PREFIX}{sample_label}.json"


def record_exists(project: Project, sample_label: str) -> bool:
    return record_path(project, sample_label).is_file()


def load_record(project: Project, sample_label: str) -> dict[str, Any] | None:
    p = record_path(project, sample_label)
    if not p.is_file():
        return None
    with p.open(encoding="utf-8") as fh:
        return json.load(fh)


def save_record(project: Project, sample_label: str, record: dict[str, Any]) -> None:
    p = record_path(project, sample_label)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, ensure_ascii=False)
    tmp.replace(p)


def delete_record(project: Project, sample_label: str) -> None:
    p = record_path(project, sample_label)
    if p.is_file():
        p.unlink()


def build_new_record(project: Project, sample_label: str) -> dict[str, Any]:
    return {
        "test_id":      TEST_ID,
        "sample_label": sample_label,
        "technician":   "",
        "saved_at":     datetime.now().isoformat(timespec="seconds"),
        "inputs":       {"files": [], "notes": ""},
        "results":      {},
        "edit_history": [],
    }
