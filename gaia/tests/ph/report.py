"""
pH (ASTM D4972) — PDF report generator.

One PDF per sample's pH record, saved under
    <workspace>/reports/ph__<sample-label>.pdf

Sections:
  01 · SESSION       — project, sample, technician, pH meter
  02 · pH IN WATER   — run table (soil mass / vol / pH) + average
  03 · pH IN CaCl2   — same structure, omitted when CaCl2 not performed
  04 · RESULTS       — summary kv (averages highlighted)
  05 · NOTES         — free-text, omitted when empty
  APPENDIX           — audit trail, omitted when no edits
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
# Palette — same tokens used across all GAIA PDFs.
# -----------------------------------------------------------------------------

PAPER       = colors.HexColor("#efe8d4")
PAPER_SOFT  = colors.HexColor("#f7f2e2")
INK         = colors.HexColor("#1c1a15")
INK_SOFT    = colors.HexColor("#6a6758")
INK_MUTED   = colors.HexColor("#8f8a76")
LINE        = colors.HexColor("#c9c0a6")
CLAY        = colors.HexColor("#a24518")


# -----------------------------------------------------------------------------
# Path helpers
# -----------------------------------------------------------------------------

REPORT_PREFIX = "ph"


def report_path(project: Project, sample_label: str) -> Path:
    """Absolute path for this sample's pH PDF."""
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
        "eyebrow":      ps("ph_eyebrow",      fontSize=8,  textColor=colors.HexColor(muted), spaceAfter=6),
        "display":      ps("ph_display",      fontSize=20, fontName="Helvetica-Bold",
                           textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":         ps("ph_lede",         fontSize=10, textColor=colors.HexColor(muted),
                           leading=14, spaceAfter=14),
        "section":      ps("ph_section",      fontSize=9,  fontName="Helvetica-Bold",
                           textColor=colors.HexColor(bronze), spaceBefore=16, spaceAfter=6),
        "body":         ps("ph_body",         fontSize=9,  textColor=colors.HexColor(ink), spaceAfter=3),
        "body_muted":   ps("ph_body_muted",   fontSize=9,  textColor=colors.HexColor(muted), spaceAfter=3),
        "warning":      ps("ph_warning",      fontSize=8,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "audit":        ps("ph_audit",        fontSize=8,  fontName="Courier",
                           textColor=colors.HexColor(muted), leading=11, spaceAfter=3),
        "table_header": ps("ph_table_header", fontSize=8,  fontName="Courier-Bold",
                           textColor=colors.HexColor(ink), leading=10),
        "table_cell":   ps("ph_table_cell",   fontSize=9,  textColor=colors.HexColor(ink), leading=11),
        "table_avg":    ps("ph_table_avg",    fontSize=9,  fontName="Helvetica-Bold",
                           textColor=colors.HexColor(ink), leading=11),
    }


# -----------------------------------------------------------------------------
# Main entry point
# -----------------------------------------------------------------------------

def generate_report(
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> Path:
    """Render the pH PDF for one record and return its path.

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
        title=f"pH — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    styles = _styles()
    inputs = record.get("inputs", {})
    results = record.get("results", {})

    # ---- Title block --------------------------------------------------------
    story.append(Paragraph(f"Project {project.code}", styles["eyebrow"]))
    story.append(Paragraph(f"pH — {sample.label}", styles["display"]))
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

    # ---- 01 · SESSION -------------------------------------------------------
    _append_session_section(story, styles, project, sample, record)

    # ---- 02 · pH IN WATER ---------------------------------------------------
    _append_water_section(story, styles, inputs, results)

    # ---- 03 · pH IN CaCl2 ---------------------------------------------------
    if inputs.get("cacl2_enabled"):
        _append_cacl2_section(story, styles, inputs, results)

    # ---- 04 · RESULTS -------------------------------------------------------
    _append_results_section(story, styles, inputs, results)

    # ---- 05 · NOTES ---------------------------------------------------------
    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("05 · NOTES", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    # ---- Audit trail appendix -----------------------------------------------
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

def _append_session_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> None:
    story.append(Paragraph("01 · SESSION", styles["section"]))

    meter_id = record.get("ph_meter_equipment_id") or "—"
    meter_label = "—"
    for eq in project.equipment:
        if eq.id == meter_id:
            specs = eq.specs or {}
            parts = [eq.label]
            if specs.get("model"):
                parts.append(specs["model"])
            if specs.get("accuracy"):
                parts.append(f"±{specs['accuracy']}")
            if specs.get("calibration_date"):
                parts.append(f"cal {specs['calibration_date']}")
            meter_label = "   ·   ".join(parts)
            break
    else:
        if meter_id != "—":
            meter_label = meter_id

    story.append(_kv_table([
        ("Project",           f"{project.code} — {project.name}"),
        ("Location",          project.location or "—"),
        ("Sample label",      sample.label),
        ("Sample alias",      sample.alias or "—"),
        ("Soil type",         record.get("soil_type", "—")),
        ("Technician",        record.get("technician", "—")),
        ("Saved at",          record.get("saved_at", "—")),
        ("pH meter",          meter_label),
    ]))


def _append_water_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("02 · pH IN WATER", styles["section"]))
    runs = inputs.get("water_runs") or []
    ph_runs = results.get("ph_water_runs") or []
    avg = results.get("ph_water_avg")
    story.append(_runs_table(
        runs=runs,
        ph_readings=ph_runs,
        volume_key="water_volume_ml",
        volume_col_label="Water vol (mL)",
        avg=avg,
        styles=styles,
    ))


def _append_cacl2_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("03 · pH IN CaCl2  (0.01 M)", styles["section"]))
    runs = inputs.get("cacl2_runs") or []
    ph_runs = results.get("ph_cacl2_runs") or []
    avg = results.get("ph_cacl2_avg")
    story.append(_runs_table(
        runs=runs,
        ph_readings=ph_runs,
        volume_key="cacl2_volume_ml",
        volume_col_label="CaCl2 vol (mL)",
        avg=avg,
        styles=styles,
    ))


def _append_results_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    sec_num = "04" if inputs.get("cacl2_enabled") else "03"
    story.append(Paragraph(f"{sec_num} · RESULTS SUMMARY", styles["section"]))

    n_water = len(results.get("ph_water_runs") or [])
    rep_label = (
        f"{n_water} replicate{'s' if n_water != 1 else ''}"
    )

    rows: list[tuple[str, str]] = [
        ("pH in water — avg", _fmt_num(results.get("ph_water_avg"), 2)),
        ("pH in water — replicates", rep_label),
    ]

    if inputs.get("cacl2_enabled") and results.get("ph_cacl2_avg") is not None:
        n_cacl2 = len(results.get("ph_cacl2_runs") or [])
        rows.append((
            "pH in CaCl2 — avg",
            _fmt_num(results.get("ph_cacl2_avg"), 2),
        ))
        rows.append((
            "pH in CaCl2 — replicates",
            f"{n_cacl2} replicate{'s' if n_cacl2 != 1 else ''}",
        ))

    story.append(_kv_table(rows, emphasis_last=False))


# -----------------------------------------------------------------------------
# Runs table
# -----------------------------------------------------------------------------

def _runs_table(
    *,
    runs: list[dict[str, Any]],
    ph_readings: list[float],
    volume_key: str,
    volume_col_label: str,
    avg: float | None,
    styles: dict[str, ParagraphStyle],
) -> Table:
    """Compact table: Run | Soil mass (g) | Volume (mL) | pH reading.
    Last row is the average, bold and ruled above.
    """
    # Column widths (total 6.5 inch within 7.0 inch usable)
    col_widths = [0.55 * inch, 1.75 * inch, 1.75 * inch, 2.0 * inch]

    def _h(text: str) -> Paragraph:
        return Paragraph(text, styles["table_header"])

    def _c(text: str) -> Paragraph:
        return Paragraph(text, styles["table_cell"])

    def _a(text: str) -> Paragraph:
        return Paragraph(text, styles["table_avg"])

    header = [_h("Run"), _h("Soil mass (g)"), _h(volume_col_label), _h("pH")]
    data: list[list] = [header]

    for i, run in enumerate(runs):
        ph_val = ph_readings[i] if i < len(ph_readings) else None
        data.append([
            _c(str(i + 1)),
            _c(_fmt_num(run.get("soil_mass_g"), 2)),
            _c(_fmt_num(run.get(volume_key), 1)),
            _c(_fmt_num(ph_val, 2)),
        ])

    avg_str = _fmt_num(avg, 2) if avg is not None else "—"
    data.append([_a("Avg"), _a(""), _a(""), _a(avg_str)])

    t = Table(data, colWidths=col_widths, hAlign="LEFT")

    last = len(data) - 1
    t.setStyle(TableStyle([
        # Header row
        ("BACKGROUND",   (0, 0), (-1, 0), PAPER),
        ("LINEBELOW",    (0, 0), (-1, 0), 0.5, INK_SOFT),
        # All cells
        ("FONTNAME",     (0, 0), (-1, -1), "Courier"),
        ("FONTSIZE",     (0, 0), (-1, -1), 9),
        ("TEXTCOLOR",    (0, 0), (-1, -1), INK),
        ("LINEBELOW",    (0, 0), (-1, -2), 0.25, LINE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("LEFTPADDING",  (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        # Average row
        ("LINEABOVE",    (0, last), (-1, last), 0.75, INK),
        ("FONTNAME",     (0, last), (-1, last), "Times-Bold"),
        ("FONTSIZE",     (0, last), (-1, last), 10),
    ]))
    return t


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

    prev = entry.get("previous") or {}
    prev_results = prev.get("results") or {}

    rows: list[tuple[str, str]] = []
    w_avg = prev_results.get("ph_water_avg")
    if w_avg is not None:
        rows.append(("Prev. pH (water avg)", _fmt_num(w_avg, 2)))
    c_avg = prev_results.get("ph_cacl2_avg")
    if c_avg is not None:
        rows.append(("Prev. pH (CaCl2 avg)", _fmt_num(c_avg, 2)))
    prev_runs = (prev.get("inputs") or {}).get("water_runs") or []
    if prev_runs:
        rows.append(("Prev. water run count", str(len(prev_runs))))

    if rows:
        flows.append(_kv_table(rows))
    return flows


# -----------------------------------------------------------------------------
# Common table helper
# -----------------------------------------------------------------------------

def _kv_table(
    rows: list[tuple[str, str]],
    *,
    emphasis_last: bool = False,
) -> Table:
    """Key/value table used throughout the report."""
    data = [[k, v] for k, v in rows]
    t = Table(
        data,
        colWidths=[2.6 * inch, 3.6 * inch],
        hAlign="LEFT",
    )
    style = [
        ("FONTNAME",     (0, 0), (0, -1), "Courier"),
        ("FONTSIZE",     (0, 0), (0, -1), 9),
        ("TEXTCOLOR",    (0, 0), (0, -1), INK_SOFT),
        ("FONTNAME",     (1, 0), (1, -1), "Times-Roman"),
        ("FONTSIZE",     (1, 0), (1, -1), 10),
        ("TEXTCOLOR",    (1, 0), (1, -1), INK),
        ("LINEBELOW",    (0, 0), (-1, -1), 0.25, LINE),
        ("VALIGN",       (0, 0), (-1, -1), "TOP"),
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
# Page decoration — header band + footer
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
    canvas.drawString(left, h - 0.34 * inch, "GAIA  ·  pH")

    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(right, h - 0.34 * inch, TEST_CODE)

    # Page number centered in footer
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()
