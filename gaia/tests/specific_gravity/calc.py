"""
Specific Gravity (ASTM D854 Method B) — calculation engine.

Pure functions. No Qt, no I/O. Takes a structured inputs dict and
returns a SpecificGravityResult.

Equations:
    Per replicate:
        Gs(t)   = M_s / (M_s + M_pw,t - M_pws,t)
        Gs(20)  = K(T_end) × Gs(t)

    Moist-soil prep:
        M_s = M_moist / (1 + w/100)

    Across replicates:
        Gs_mean   = arithmetic mean of Gs(20) values
        Gs_range  = max - min of Gs(20)
        Gs_stddev = sample standard deviation (N-1 in the denominator)

Warnings:
  - Test temperature outside D854 K-table range (15–30 °C)
  - |T_end - T_start| > 1 °C
  - Neither vacuum nor boiling de-airing recorded
  - Replicate range > 0.06 (D854 tolerance)
  - Negative or non-physical Gs (computational sanity)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .protocol import (
    REPLICATE_TOLERANCE_GS,
    TEMP_DELTA_WARNING_C,
    K_TABLE_T_MIN,
    K_TABLE_T_MAX,
    k_factor,
)


# -----------------------------------------------------------------------------
# Result containers
# -----------------------------------------------------------------------------

@dataclass
class RunResult:
    """Per-run computed values for one replicate."""
    gs_at_t: float | None = None
    gs_at_20c: float | None = None
    k_factor: float | None = None
    temp_end_used_c: float | None = None
    m_s_used_g: float | None = None       # back-computed if moist
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "gs_at_t": self.gs_at_t,
            "gs_at_20c": self.gs_at_20c,
            "k_factor": self.k_factor,
            "temp_end_used_c": self.temp_end_used_c,
            "m_s_used_g": self.m_s_used_g,
            "warnings": list(self.warnings),
        }


@dataclass
class SpecificGravityResult:
    """Aggregate result across one or more replicate runs."""
    runs: list[RunResult] = field(default_factory=list)

    # Aggregate stats — only meaningful when ≥ 1 successful run.
    # The "reported" Gs is the mean of all successful runs.
    gs_at_20c_reported: float | None = None
    gs_at_20c_mean: float | None = None
    gs_at_20c_range: float | None = None
    gs_at_20c_stddev: float | None = None
    range_exceeds_tolerance: bool | None = None

    # Counts for the report
    n_runs_total: int = 0
    n_runs_valid: int = 0

    # Provenance of w (for moist-soil prep)
    w_used_pct: float | None = None
    w_source: str | None = None     # "manual" | "mc_record"

    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "runs": [r.to_dict() for r in self.runs],
            "gs_at_20c_reported": self.gs_at_20c_reported,
            "gs_at_20c_mean": self.gs_at_20c_mean,
            "gs_at_20c_range": self.gs_at_20c_range,
            "gs_at_20c_stddev": self.gs_at_20c_stddev,
            "range_exceeds_tolerance": self.range_exceeds_tolerance,
            "n_runs_total": self.n_runs_total,
            "n_runs_valid": self.n_runs_valid,
            "w_used_pct": self.w_used_pct,
            "w_source": self.w_source,
            "warnings": list(self.warnings),
        }


# -----------------------------------------------------------------------------
# Main entry point
# -----------------------------------------------------------------------------

def compute_specific_gravity(
    inputs: dict[str, Any],
    *,
    w_pct_from_mc: float | None = None,
) -> SpecificGravityResult:
    """Compute Gs across all replicate runs.

    `inputs` structure:
        {
          "soil_prep": "dry" | "moist",
          "moist_w_pct_source": "manual" | "mc_record",
          "moist_w_pct": float,         # only relevant when soil_prep=moist
          "runs": [
            {
              "pycnometer_id": str,
              "m_s_g": float,           # when soil_prep=dry
              "m_moist_g": float,       # when soil_prep=moist
              "m_pw_t_g": float,
              "m_pws_t_g": float,
              "temp_start_c": float,
              "temp_end_c": float,
              "deairing_vacuum": bool,
              "deairing_boiling": bool
            }, ...
          ]
        }

    `w_pct_from_mc` is supplied separately by the caller when MC is the
    chosen w source. The calc uses this if soil_prep is moist and source
    is mc_record; otherwise it uses `moist_w_pct` directly.
    """
    result = SpecificGravityResult()

    soil_prep = inputs.get("soil_prep", "dry")
    runs = inputs.get("runs") or []
    result.n_runs_total = len(runs)

    # Resolve w for moist-soil prep.
    w_pct, w_source = _resolve_w(inputs, w_pct_from_mc)
    result.w_used_pct = w_pct
    result.w_source = w_source

    if soil_prep == "moist" and w_pct is None:
        result.warnings.append(
            "Moist-soil preparation selected but no water content was "
            "supplied. Per-run Gs cannot be computed."
        )
        # Still emit empty RunResults so the UI/PDF render structure
        # consistent with normal flow.
        for _ in runs:
            result.runs.append(RunResult())
        return result

    # Compute each run.
    successful_gs_20c: list[float] = []
    for run_in in runs:
        run_out = _compute_single_run(run_in, soil_prep, w_pct)
        result.runs.append(run_out)
        if run_out.gs_at_20c is not None:
            successful_gs_20c.append(run_out.gs_at_20c)

    result.n_runs_valid = len(successful_gs_20c)

    # Aggregate stats.
    if successful_gs_20c:
        result.gs_at_20c_mean = sum(successful_gs_20c) / len(successful_gs_20c)
        result.gs_at_20c_reported = result.gs_at_20c_mean
        if len(successful_gs_20c) >= 2:
            result.gs_at_20c_range = (
                max(successful_gs_20c) - min(successful_gs_20c)
            )
            # Sample stddev (N-1).
            mean = result.gs_at_20c_mean
            sq_dev = sum((x - mean) ** 2 for x in successful_gs_20c)
            result.gs_at_20c_stddev = math.sqrt(sq_dev / (len(successful_gs_20c) - 1))
            result.range_exceeds_tolerance = (
                result.gs_at_20c_range > REPLICATE_TOLERANCE_GS
            )
            if result.range_exceeds_tolerance:
                result.warnings.append(
                    f"Replicate range {result.gs_at_20c_range:.4f} > "
                    f"{REPLICATE_TOLERANCE_GS:.2f} (D854 tolerance). "
                    "Investigate before reporting."
                )

    return result


# -----------------------------------------------------------------------------
# Per-run computation
# -----------------------------------------------------------------------------

def _compute_single_run(
    run: dict[str, Any],
    soil_prep: str,
    w_pct: float | None,
) -> RunResult:
    out = RunResult()

    # Resolve M_s.
    if soil_prep == "moist":
        m_moist = _num(run.get("m_moist_g"))
        if m_moist is None or m_moist <= 0:
            out.warnings.append("M_moist missing or non-positive.")
            return out
        if w_pct is None:
            out.warnings.append("w (water content) not available.")
            return out
        m_s = m_moist / (1.0 + w_pct / 100.0)
    else:
        m_s = _num(run.get("m_s_g"))
    if m_s is None or m_s <= 0:
        out.warnings.append("M_s (dry mass) missing or non-positive.")
        return out
    out.m_s_used_g = m_s

    m_pw = _num(run.get("m_pw_t_g"))
    m_pws = _num(run.get("m_pws_t_g"))
    if m_pw is None or m_pws is None:
        out.warnings.append("Pycnometer masses missing.")
        return out

    # D854 Gs equation:
    #   Gs(t) = M_s / (M_s + M_pw - M_pws)
    # The denominator can vanish or go negative on bad data — guard.
    denom = m_s + m_pw - m_pws
    if denom <= 0:
        out.warnings.append(
            "Non-physical mass relationship: M_s + M_pw,t must be "
            "greater than M_pws,t. Re-check the weighings."
        )
        return out
    out.gs_at_t = m_s / denom

    # Temperatures and K factor.
    t_start = _num(run.get("temp_start_c"))
    t_end = _num(run.get("temp_end_c"))
    if t_end is None:
        out.warnings.append("End temperature missing — cannot apply K factor.")
        return out
    out.temp_end_used_c = t_end

    if t_start is not None and abs(t_end - t_start) > TEMP_DELTA_WARNING_C:
        out.warnings.append(
            f"Temperature drift {abs(t_end - t_start):.2f} °C exceeds "
            f"{TEMP_DELTA_WARNING_C:.1f} °C tolerance between start and end."
        )

    if t_end < K_TABLE_T_MIN or t_end > K_TABLE_T_MAX:
        out.warnings.append(
            f"End temperature {t_end:.1f} °C is outside the D854 "
            f"K-table range ({K_TABLE_T_MIN:.0f}–{K_TABLE_T_MAX:.0f} °C). "
            "Gs(20°C) cannot be computed."
        )
        return out

    K = k_factor(t_end)
    if K is None:
        out.warnings.append("K factor lookup returned None.")
        return out
    out.k_factor = K
    out.gs_at_20c = K * out.gs_at_t

    # Sanity: Gs(20°C) for real soils is roughly 2.4–3.0. Outside that
    # range is almost always a data-entry error.
    if not (2.0 <= out.gs_at_20c <= 3.5):
        out.warnings.append(
            f"Gs(20°C) = {out.gs_at_20c:.4f} is outside the typical "
            "2.0–3.5 range for soils. Check the inputs."
        )

    # De-airing record.
    vac = bool(run.get("deairing_vacuum"))
    boil = bool(run.get("deairing_boiling"))
    if not vac and not boil:
        out.warnings.append(
            "No de-airing method recorded. D854 Method B requires "
            "vacuum, boiling, or both."
        )

    return out


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def _resolve_w(
    inputs: dict[str, Any],
    w_pct_from_mc: float | None,
) -> tuple[float | None, str | None]:
    """Pick the water content value and tag its source.

    Only relevant when soil_prep == "moist". For dry prep, returns
    (None, None) and the caller doesn't use them.
    """
    if inputs.get("soil_prep") != "moist":
        return None, None
    source = inputs.get("moist_w_pct_source")
    if source == "mc_record":
        if w_pct_from_mc is None:
            return None, "mc_record"
        return float(w_pct_from_mc), "mc_record"
    if source == "manual":
        v = _num(inputs.get("moist_w_pct"))
        if v is None:
            return None, "manual"
        return v, "manual"
    return None, None


def _num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None