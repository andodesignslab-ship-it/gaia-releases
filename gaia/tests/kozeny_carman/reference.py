"""
Organic-content reference relations for the organic-corrected KC estimate.

Lab-wide (not per project). Stored at
    <WORKSPACE_ROOT>/_reference/organic_kc_reference.json
with attached graph images copied into
    <WORKSPACE_ROOT>/_reference/graphs/

Two relations, both functions of organic content (LOI, %):

  rho_d_relation — Adams (1973) mixing model
        1/ρd = f_OM/ρ_OM + (1 − f_OM)/ρ_min,   f_OM = LOI/100 = 1.724·SOC/100
  whc_relation   — saturating (hyperbolic) fit
        SOM = a·WHC/(b + WHC)       (SOM = LOI %, WHC = % at saturation)

DEFAULTS are the lab's own fits, supplied 2026-12-02 (GAIA S-001–S-033, n = 32,
Falcon tubes):
    Adams:      ρ_OM = 0.088 g/cm³, ρ_min = 2.53 g/cm³, R² = 0.86
                SOC range ≈ 1.9–53 %  →  LOI ≈ 3.3–92 %
    Saturating: a = 176, b = 543, R² = 0.78  (linear fit R² = 0.71)
                LOI range ≈ 3–92 %, WHC ≈ 10–670 %

Editing keeps the previous values in `history` (who, when, reason).
"""

from __future__ import annotations

import copy
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from ...config import WORKSPACE_ROOT

REFERENCE_DIR: Path = WORKSPACE_ROOT / "_reference"
REFERENCE_FILE: Path = REFERENCE_DIR / "organic_kc_reference.json"
GRAPHS_DIR: Path = REFERENCE_DIR / "graphs"

RELATION_KEYS = ("rho_d_relation", "whc_relation")

DEFAULT_REFERENCE: dict[str, Any] = {
    "is_default": True,
    "updated_at": None,
    "updated_by": None,
    "rho_d_relation": {
        "model": "adams_1973",
        "title": "Dry bulk density vs. organic content",
        "rho_om": 0.088,
        "rho_min": 2.53,
        "r2": 0.86,
        "n_points": 32,
        "loi_min": 3.3,
        "loi_max": 91.9,
        "source": "GAIA S-001–S-033 (Falcon tubes). Adams (1973) mixing model, "
                  "nonlinear least squares; SOC = SOM/1.724 (van Bemmelen).",
        "graph_file": None,
    },
    "whc_relation": {
        "model": "saturating",
        "title": "Organic matter vs. water holding capacity",
        "a": 176.0,
        "b": 543.0,
        "r2": 0.78,
        "n_points": 32,
        "loi_min": 3.0,
        "loi_max": 92.0,
        "source": "GAIA S-001–S-033 (Falcon tubes). Empirical saturating (hyperbolic) "
                  "model, nonlinear least squares; linear fit R² = 0.71 for comparison.",
        "graph_file": None,
    },
    "history": [],
}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load_reference() -> dict[str, Any]:
    """Saved reference, or a copy of DEFAULT_REFERENCE when none saved yet.

    Missing keys in an older file are filled from the defaults.
    """
    ref = copy.deepcopy(DEFAULT_REFERENCE)
    if REFERENCE_FILE.is_file():
        try:
            saved = json.loads(REFERENCE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return ref
        for k in RELATION_KEYS:
            ref[k].update(saved.get(k) or {})
        for k in ("updated_at", "updated_by", "history"):
            if k in saved:
                ref[k] = saved[k]
        ref["is_default"] = False
    return ref


def save_reference(
    rho_d_relation: dict[str, Any],
    whc_relation: dict[str, Any],
    updated_by: str,
    reason: str,
) -> dict[str, Any]:
    """Persist new relation values; snapshot the previous ones into history."""
    current = load_reference()
    history = list(current.get("history") or [])
    if not current.get("is_default"):
        history.append({
            "updated_at": current.get("updated_at"),
            "updated_by": current.get("updated_by"),
            "replaced_at": _now_iso(),
            "replaced_by": updated_by,
            "reason": reason,
            "rho_d_relation": current["rho_d_relation"],
            "whc_relation": current["whc_relation"],
        })
    new = {
        "updated_at": _now_iso(),
        "updated_by": updated_by,
        "rho_d_relation": rho_d_relation,
        "whc_relation": whc_relation,
        "history": history,
    }
    REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = REFERENCE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(new, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REFERENCE_FILE)
    new["is_default"] = False
    return new


def import_graph(src: Path, relation_key: str) -> str:
    """Copy an image into the reference graphs folder; return its file name."""
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{relation_key}__{stamp}{src.suffix.lower()}"
    shutil.copy2(src, GRAPHS_DIR / name)
    return name


def graph_path(file_name: str | None) -> Path | None:
    if not file_name:
        return None
    p = GRAPHS_DIR / file_name
    return p if p.is_file() else None
