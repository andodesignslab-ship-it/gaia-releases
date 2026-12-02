"""
Specific Gravity (ASTM D854 Method B) — PDF report generator.

Saved to: <workspace>/reports/specific_gravity__<sample-label>.pdf

Page structure:
  GAIA header band + footer on every page.
  01 · SESSION
  02 · SOIL PREPARATION    (dry or moist with w provenance)
  03 · DE-AIRING
  04 · REPLICATE RUNS      (multi-column table, one row per run)
  05 · RESULTS             (Gs reported, replicate stats, tolerance)
  06 · WARNINGS            (if any)
  07 · NOTES               (if any)
  APPENDIX · AUDIT TRAIL   (if edit_history non-empty)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether,
)

from ...models import Project, Sample
from ... import storage as _root_storage
from .protocol import TEST_CODE


# -----------------------------------------------------------------------------
# Palette — identical tokens to Density/MC for visual consistency.
# -----------------------------------------------------------------------------

PAPER      = colors.HexColor("#efe8d4")
PAPER_SOFT = colors.HexColor("#f7f2e2")
INK        = colors.HexColor("#1c1a15")
INK_SOFT   = colors.HexColor("#6a6758")
INK_MUTED  = colors.HexColor("#8f8a76")
LINE       = colors.HexColor("#c9c0a6")
CLAY       = colors.HexColor("#a24518")
DANGER     = colors.HexColor("#8a1b1b")
MOSS       = colors.HexColor("#4d5f26")


# -----------------------------------------------------------------------------
# Path helpers
# -----------------------------------------------------------------------------

REPORT_PREFIX = "specific_gravity"


def report_path(project: Project, sample_label: str) -> Path:
    return (
        _root_storage.project_path(project)
        / "reports"
        / f"{REPORT_PREFIX}__{sample_label}.pdf"
    )


# -----------------------------------------------------------------------------
# Formatting helpers
# -----------------------------------------------------------------------------

def _fmt_num(v: Any, decimals: int = 2, suffix: str = "") -> str:
    if v is None or v == "":
        return "—"
    try:
        s = f"{float(v):.{decimals}f}"
        return f"{s} {suffix}" if suffix else s
    except (TypeError, ValueError):
        return str(v)


def _fmt_text(v: Any) -> str:
    if v is None:
        return "—"
    s = str(v).strip()
    return s if s else "—"


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "eyebrow":    ps("sg_eyebrow",    fontSize=8,  textColor=colors.HexColor(muted), spaceAfter=6),
        "display":    ps("sg_display",    fontSize=20, fontName="Helvetica-Bold",
                         textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":       ps("sg_lede",       fontSize=10, textColor=colors.HexColor(muted),
                         leading=14, spaceAfter=14),
        "section":    ps("sg_section",    fontSize=9,  fontName="Helvetica-Bold",
                         textColor=colors.HexColor(bronze), spaceBefore=16, spaceAfter=6),
        "body":       ps("sg_body",       fontSize=9,  textColor=colors.HexColor(ink), spaceAfter=3),
        "body_muted": ps("sg_body_muted", fontSize=9,  textColor=colors.HexColor(muted), spaceAfter=3),
        "warning":    ps("sg_warning",    fontSize=8,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "audit":      ps("sg_audit",      fontSize=8,  fontName="Courier",
                         textColor=colors.HexColor(muted), leading=11, spaceAfter=3),
        "pending":    ps("sg_pending",    fontSize=9,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "caption":    ps("sg_caption",    fontSize=8,  textColor=colors.HexColor(muted),
                         leading=11, spaceAfter=3),
    }


# -----------------------------------------------------------------------------
# Main entry point
# -----------------------------------------------------------------------------

def generate_report(
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> Path:
    """Render the SG PDF for one record and return its path.

    Overwrites any existing PDF at the same location.
    """
    out = report_path(project, sample.label)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=1.0 * inch,
        bottomMargin=0.7 * inch,
        title=f"Specific Gravity — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    styles = _styles()
    inputs  = record.get("inputs", {})
    results = record.get("results", {})

    # ---- Title block -------------------------------------------------------
    story.append(Paragraph(f"Project {project.code}", styles["eyebrow"]))
    story.append(Paragraph(
        f"Specific Gravity — {sample.label}", styles["display"],
    ))
    edit_count = len(record.get("edit_history") or [])
    meta_line = (
        f"<i>{project.name} · Soil type: {record.get('soil_type', '—')}"
        + (f" · {edit_count} edit(s) on record" if edit_count else "")
        + "</i>"
    )
    story.append(Paragraph(meta_line, styles["lede"]))
    if edit_count:
        story.append(Paragraph(
            f"This record was edited {edit_count} time(s). "
            "See the audit trail at the end of this report.",
            styles["warning"],
        ))

    # ---- 01 · SESSION ------------------------------------------------------
    story.append(Paragraph("01 · SESSION", styles["section"]))
    story.append(_kv_table([
        ("Project",             f"{project.code} — {project.name}"),
        ("Location",            project.location or "—"),
        ("Sample label",        sample.label),
        ("Sample alias",        sample.alias or "—"),
        ("Soil type",           record.get("soil_type", "—")),
        ("Technician",          record.get("technician", "—")),
        ("Saved at",            record.get("saved_at", "—")),
        ("Balance equipment id", record.get("balance_equipment_id") or "—"),
        ("Pycnometer equipment id",
         inputs.get("pycnometer_equipment_id") or "—"),
    ]))

    # ---- 02 · SOIL PREPARATION ---------------------------------------------
    _append_soil_prep_section(story, styles, inputs, results)

    # ---- 03 · DE-AIRING ----------------------------------------------------
    _append_deairing_section(story, styles, inputs)

    # ---- 04 · REPLICATE RUNS -----------------------------------------------
    _append_replicate_runs_section(story, styles, inputs, results)

    # ---- 05 · RESULTS -------------------------------------------------------
    _append_results_section(story, styles, results)

    # ---- 06 · WARNINGS -------------------------------------------------------
    all_warnings: list[str] = list(results.get("warnings") or [])
    for run_r in (results.get("runs") or []):
        all_warnings.extend(run_r.get("warnings") or [])
    if all_warnings:
        story.append(Paragraph("06 · WARNINGS", styles["section"]))
        for w in all_warnings:
            story.append(Paragraph(f"• {w}", styles["warning"]))

    # ---- 07 · NOTES ---------------------------------------------------------
    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("07 · NOTES", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    # ---- Audit trail appendix ----------------------------------------------
    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · AUDIT TRAIL", styles["section"]))
        story.append(Paragraph(
            f"This record has been edited {len(history)} time(s). "
            "Each entry captures the previous inputs, previous results, "
            "who made the change, and the reason provided.",
            styles["body_muted"],
        ))
        story.append(Spacer(1, 6))
        for i, entry in enumerate(history, 1):
            story.append(KeepTogether(
                _audit_entry_flowables(entry, i, styles)
            ))
            story.append(Spacer(1, 10))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# -----------------------------------------------------------------------------
# Section builders
# -----------------------------------------------------------------------------

def _append_soil_prep_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("02 · SOIL PREPARATION", styles["section"]))
    soil_prep = inputs.get("soil_prep", "dry")

    if soil_prep == "moist":
        w_source = inputs.get("moist_w_pct_source")
        w_used   = results.get("w_used_pct")
        if w_source == "mc_record":
            w_label = "Moisture Content record"
            w_val   = _fmt_num(w_used, 2, "%")
        elif w_source == "manual":
            w_label = "Manual entry"
            w_val   = _fmt_num(inputs.get("moist_w_pct"), 2, "%")
        else:
            w_label = "—"
            w_val   = "—"
        rows = [
            ("Specimen type",            "Moist soil"),
            ("Water content (w) source", w_label),
            ("Water content (w) used",   w_val),
        ]
    else:
        rows = [("Specimen type", "Oven-dried soil (dry)")]

    story.append(_kv_table(rows))


def _append_deairing_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
) -> None:
    story.append(Paragraph("03 · DE-AIRING", styles["section"]))
    vacuum  = inputs.get("deairing_vacuum", False)
    boiling = inputs.get("deairing_boiling", False)
    story.append(_kv_table([
        ("Vacuum",   "Yes" if vacuum  else "Not recorded"),
        ("Boiling",  "Yes" if boiling else "Not recorded"),
    ]))
    if not vacuum and not boiling:
        story.append(Paragraph(
            "Neither de-airing method was recorded. "
            "D854 Method B requires vacuum, boiling, or both.",
            styles["warning"],
        ))


def _append_replicate_runs_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("04 · REPLICATE RUNS", styles["section"]))

    runs_in  = inputs.get("runs") or []
    runs_res = results.get("runs") or []
    soil_prep = inputs.get("soil_prep", "dry")

    if not runs_in:
        story.append(Paragraph("No replicate runs recorded.", styles["body_muted"]))
        return

    tbl, footnote = _replicate_table(runs_in, runs_res, soil_prep)
    story.append(tbl)

    if footnote:
        story.append(Spacer(1, 4))
        story.append(Paragraph(footnote, styles["caption"]))

    # Per-run warnings shown below the table
    per_run_warns: list[str] = []
    for i, rr in enumerate(runs_res):
        for w in (rr.get("warnings") or []):
            per_run_warns.append(f"Run {i + 1}: {w}")
    if per_run_warns:
        story.append(Spacer(1, 4))
        for w in per_run_warns:
            story.append(Paragraph(f"• {w}", styles["warning"]))


def _append_results_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("05 · RESULTS", styles["section"]))

    gs_reported = results.get("gs_at_20c_reported")
    if gs_reported is None:
        story.append(Paragraph(
            "<b>Gs(20°C) could not be computed.</b>  Check the run inputs "
            "for missing masses or out-of-range temperatures.",
            styles["pending"],
        ))
        return

    n_total = results.get("n_runs_total", 0)
    n_valid = results.get("n_runs_valid", 0)

    rows: list[tuple[str, str]] = [
        ("Gs(20°C) reported (mean)", _fmt_num(gs_reported, 4)),
    ]
    if n_total > 1:
        rows.append(("Replicates (valid / total)", f"{n_valid} / {n_total}"))
        gs_range = results.get("gs_at_20c_range")
        gs_std   = results.get("gs_at_20c_stddev")
        if isinstance(gs_range, (int, float)):
            rows.append(("Replicate range",  _fmt_num(gs_range, 4)))
        if isinstance(gs_std, (int, float)):
            rows.append(("Std deviation",    _fmt_num(gs_std, 4)))

        exceeds = results.get("range_exceeds_tolerance")
        if exceeds is True:
            tol_text = "FAIL — range > 0.06 (D854 §11.5 tolerance)"
        elif exceeds is False:
            tol_text = "PASS — range ≤ 0.06 (D854 §11.5)"
        else:
            tol_text = "—"
        rows.append(("D854 replicate tolerance", tol_text))

    story.append(_kv_table(rows, emphasis_last=True))


# -----------------------------------------------------------------------------
# Replicate runs table
# -----------------------------------------------------------------------------

def _replicate_table(
    runs_in: list[dict[str, Any]],
    runs_res: list[dict[str, Any]],
    soil_prep: str,
) -> tuple[Table, str | None]:
    """Multi-column table: one header row + one data row per replicate.

    Returns (Table, footnote_text_or_None).
    For moist prep the footnote explains M_s* back-computation.
    """
    is_moist = soil_prep == "moist"

    if is_moist:
        headers = [
            "Run", "M_moist\n(g)", "M_s*\n(g)",
            "M_pw,t\n(g)", "M_pws,t\n(g)",
            "T_start\n(°C)", "T_end\n(°C)",
            "K", "Gs(t)", "Gs(20°C)",
        ]
        col_w = [
            0.40 * inch, 0.68 * inch, 0.68 * inch,
            0.68 * inch, 0.68 * inch,
            0.58 * inch, 0.58 * inch,
            0.55 * inch, 0.60 * inch, 0.70 * inch,
        ]
        footnote = "* M_s back-computed from M_moist and w:  M_s = M_moist / (1 + w/100)"
    else:
        headers = [
            "Run", "M_s\n(g)",
            "M_pw,t\n(g)", "M_pws,t\n(g)",
            "T_start\n(°C)", "T_end\n(°C)",
            "K", "Gs(t)", "Gs(20°C)",
        ]
        col_w = [
            0.40 * inch, 0.78 * inch,
            0.78 * inch, 0.78 * inch,
            0.64 * inch, 0.64 * inch,
            0.55 * inch, 0.64 * inch, 0.78 * inch,
        ]
        footnote = None

    data: list[list[str]] = [headers]
    n = max(len(runs_in), len(runs_res))

    for i in range(n):
        ri = runs_in[i]  if i < len(runs_in)  else {}
        rr = runs_res[i] if i < len(runs_res) else {}

        gs_t  = _fmt_num(rr.get("gs_at_t"),   4)
        gs_20 = _fmt_num(rr.get("gs_at_20c"), 4)
        k     = _fmt_num(rr.get("k_factor"),  5)

        if is_moist:
            row = [
                str(i + 1),
                _fmt_num(ri.get("m_moist_g"),  2),
                _fmt_num(rr.get("m_s_used_g"), 2),
                _fmt_num(ri.get("m_pw_t_g"),   2),
                _fmt_num(ri.get("m_pws_t_g"),  2),
                _fmt_num(ri.get("temp_start_c"), 1),
                _fmt_num(ri.get("temp_end_c"),   1),
                k, gs_t, gs_20,
            ]
        else:
            row = [
                str(i + 1),
                _fmt_num(ri.get("m_s_g"), 2),
                _fmt_num(ri.get("m_pw_t_g"),  2),
                _fmt_num(ri.get("m_pws_t_g"), 2),
                _fmt_num(ri.get("temp_start_c"), 1),
                _fmt_num(ri.get("temp_end_c"),   1),
                k, gs_t, gs_20,
            ]
        data.append(row)

    t = Table(data, colWidths=col_w, hAlign="LEFT")
    last_col = len(headers) - 1

    style = [
        # Header row
        ("FONTNAME",    (0, 0), (-1, 0), "Courier-Bold"),
        ("FONTSIZE",    (0, 0), (-1, 0), 7),
        ("TEXTCOLOR",   (0, 0), (-1, 0), INK_SOFT),
        ("LINEBELOW",   (0, 0), (-1, 0), 0.6, INK),
        ("ALIGN",       (0, 0), (-1, 0), "CENTER"),
        # Data rows
        ("FONTNAME",    (0, 1), (-1, -1), "Times-Roman"),
        ("FONTSIZE",    (0, 1), (-1, -1), 9),
        ("TEXTCOLOR",   (0, 1), (-1, -1), INK),
        ("ALIGN",       (0, 1), (-1, -1), "CENTER"),
        # Run-number column
        ("FONTNAME",    (0, 1), (0, -1), "Courier"),
        ("TEXTCOLOR",   (0, 1), (0, -1), INK_SOFT),
        # Gs(20°C) last column — bold result
        ("FONTNAME",    (last_col, 1), (last_col, -1), "Times-Bold"),
        # Grid
        ("LINEBELOW",   (0, 0), (-1, -1), 0.25, LINE),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING",  (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
    ]
    t.setStyle(TableStyle(style))
    return t, footnote


# -----------------------------------------------------------------------------
# Audit-trail helpers
# -----------------------------------------------------------------------------

def _audit_entry_flowables(
    entry: dict[str, Any], index: int, styles: dict[str, ParagraphStyle],
) -> list:
    flows: list = []
    header = (
        f"Edit #{index}  ·  {entry.get('edited_at', '—')}  ·  "
        f"by {entry.get('edited_by', '—')}"
    )
    flows.append(Paragraph(header, styles["audit"]))

    reason = entry.get("reason", "")
    if reason:
        flows.append(Paragraph(f"<i>Reason:</i> {reason}", styles["body"]))

    prev_inputs  = entry.get("previous_inputs")  or {}
    prev_results = entry.get("previous_results") or {}

    rows: list[tuple[str, str]] = []
    prev_gs = prev_results.get("gs_at_20c_reported")
    if prev_gs is not None:
        rows.append(("Prev. Gs(20°C) reported", _fmt_num(prev_gs, 4)))
    prev_range = prev_results.get("gs_at_20c_range")
    if prev_range is not None:
        rows.append(("Prev. replicate range", _fmt_num(prev_range, 4)))
    prev_prep = prev_inputs.get("soil_prep")
    if prev_prep:
        rows.append(("Prev. soil prep", prev_prep))

    if rows:
        flows.append(_kv_table(rows))
    return flows


# -----------------------------------------------------------------------------
# Common table helper (identical to Density/MC)
# -----------------------------------------------------------------------------

def _kv_table(
    rows: list[tuple[str, str]],
    *,
    emphasis_last: bool = False,
) -> Table:
    data = [[k, v] for k, v in rows]
    t = Table(
        data,
        colWidths=[2.6 * inch, 3.6 * inch],
        hAlign="LEFT",
    )
    style = [
        ("FONTNAME",    (0, 0), (0, -1), "Courier"),
        ("FONTSIZE",    (0, 0), (0, -1), 9),
        ("TEXTCOLOR",   (0, 0), (0, -1), INK_SOFT),
        ("FONTNAME",    (1, 0), (1, -1), "Times-Roman"),
        ("FONTSIZE",    (1, 0), (1, -1), 10),
        ("TEXTCOLOR",   (1, 0), (1, -1), INK),
        ("LINEBELOW",   (0, 0), (-1, -1), 0.25, LINE),
        ("VALIGN",      (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",  (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
    ]
    if emphasis_last and data:
        last = len(data) - 1
        style += [
            ("FONTNAME",  (1, last), (1, last), "Times-Bold"),
            ("FONTSIZE",  (1, last), (1, last), 11),
            ("LINEABOVE", (0, last), (-1, last), 0.75, INK),
        ]
    t.setStyle(TableStyle(style))
    return t


# -----------------------------------------------------------------------------
# Page decoration — GAIA header band + footer (identical to Density/MC)
# -----------------------------------------------------------------------------

def _on_page(canvas, doc) -> None:
    """GAIA header band + footer, painted on every page."""
    canvas.saveState()
    w, h = LETTER
    left  = 0.75 * inch
    right = w - 0.75 * inch

    # Solid dark header band
    canvas.setFillColor(colors.HexColor("#3a3028"))
    canvas.rect(0, h - 0.55 * inch, w, 0.55 * inch, fill=1, stroke=0)

    # Test name left, test code right — both white on the band
    canvas.setFont("Helvetica-Bold", 9)
    canvas.setFillColor(colors.HexColor("#faf8f5"))
    canvas.drawString(left, h - 0.34 * inch, "GAIA  ·  Specific Gravity")

    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(right, h - 0.34 * inch, TEST_CODE)

    # Page number centered in footer
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()
