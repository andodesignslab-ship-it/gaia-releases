"""
Hydrometer (ASTM D7928) — PDF report generator.

One PDF per sample's hydrometer record, saved under
    <workspace>/reports/hydrometer__<sample-label>.pdf

Sections:
  01 · SESSION       — project, sample, technician, equipment
  02 · SAMPLE DATA   — dry mass, specific gravity
  03 · READINGS      — per-time-point table (r, rd_m, Hm, D, N)
  04 · PARTICLE SIZE — clay / silt / sand fractions + USDA class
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
import io

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether,
    Image,
)

from ...models import Project, Sample
from ...ui.psd_chart import render_psd_png_bytes
from ... import storage as _root_storage
from .protocol import TEST_CODE


# ---------------------------------------------------------------------------
# Palette — same tokens across all GAIA PDFs.
# ---------------------------------------------------------------------------

PAPER      = colors.HexColor("#efe8d4")
PAPER_SOFT = colors.HexColor("#f7f2e2")
INK        = colors.HexColor("#1c1a15")
INK_SOFT   = colors.HexColor("#6a6758")
INK_MUTED  = colors.HexColor("#8f8a76")
LINE       = colors.HexColor("#c9c0a6")
CLAY       = colors.HexColor("#a24518")
GREEN      = colors.HexColor("#2a4a33")


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

REPORT_PREFIX = "hydrometer"


def report_path(project: Project, sample_label: str) -> Path:
    return (
        _root_storage.project_path(project)
        / "reports"
        / f"{REPORT_PREFIX}__{sample_label}.pdf"
    )


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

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


def _fmt_time(t_min: int | float) -> str:
    t = int(t_min)
    if t == 60:
        return "1 h"
    if t == 240:
        return "4 h"
    if t == 1440:
        return "24 h"
    return f"{t} min"


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "eyebrow":      ps("hyd_eyebrow",      fontSize=8,  textColor=colors.HexColor(muted), spaceAfter=6),
        "display":      ps("hyd_display",      fontSize=20, fontName="Helvetica-Bold",
                           textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":         ps("hyd_lede",         fontSize=10, textColor=colors.HexColor(muted),
                           leading=14, spaceAfter=14),
        "section":      ps("hyd_section",      fontSize=9,  fontName="Helvetica-Bold",
                           textColor=colors.HexColor(bronze), spaceBefore=16, spaceAfter=6),
        "body":         ps("hyd_body",         fontSize=9,  textColor=colors.HexColor(ink), spaceAfter=3),
        "body_muted":   ps("hyd_body_muted",   fontSize=9,  textColor=colors.HexColor(muted), spaceAfter=3),
        "warning":      ps("hyd_warning",      fontSize=8,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "audit":        ps("hyd_audit",        fontSize=8,  fontName="Courier",
                           textColor=colors.HexColor(muted), leading=11, spaceAfter=3),
        "highlight":    ps("hyd_highlight",    fontSize=11, fontName="Helvetica-Bold",
                           textColor=colors.HexColor("#2a4a33"), spaceAfter=4),
        "table_header": ps("hyd_table_header", fontSize=8,  fontName="Courier-Bold",
                           textColor=colors.HexColor(ink), leading=10),
        "table_cell":   ps("hyd_table_cell",   fontSize=9,  textColor=colors.HexColor(ink), leading=11),
        "table_note":   ps("hyd_table_note",   fontSize=7,  textColor=colors.HexColor(muted), spaceAfter=2),
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def generate_report(
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> Path:
    """Render the hydrometer PDF for one record. Returns the output path."""
    out = report_path(project, sample.label)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=1.0 * inch,
        bottomMargin=0.7 * inch,
        title=f"Hydrometer — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    styles = _styles()
    inputs = record.get("inputs", {})
    results = record.get("results", {})

    # ---- Title block --------------------------------------------------------
    story.append(Paragraph(f"Project {project.code}", styles["eyebrow"]))
    story.append(Paragraph(f"Hydrometer — {sample.label}", styles["display"]))
    edit_count = len(record.get("edit_history") or [])
    h_type = results.get("hydrometer_type", "—")
    meta_line = (
        f"<i>{project.name} · Soil type: {record.get('soil_type', '—')} · {h_type}"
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

    story.append(Spacer(1, 6))

    # ---- 01 · SESSION -------------------------------------------------------
    _append_session_section(story, styles, project, sample, record)

    # ---- 02 · SAMPLE DATA ---------------------------------------------------
    _append_sample_data_section(story, styles, inputs, results)

    # ---- 03 · READINGS ------------------------------------------------------
    _append_readings_section(story, styles, inputs, results)

    # ---- 04 · PARTICLE SIZE -------------------------------------------------
    _append_particle_size_section(story, styles, results)

    # ---- 05 · GRAIN-SIZE DISTRIBUTION CURVE ---------------------------------
    _append_psd_chart(story, styles, results)

    # ---- 06 · NOTES ---------------------------------------------------------
    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("06 · NOTES", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    # ---- Audit trail appendix -----------------------------------------------
    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · AUDIT TRAIL", styles["section"]))
        story.append(Paragraph(
            f"This record has been edited {len(history)} time(s). "
            "Each entry captures the previous inputs and results, "
            "who made the change, and the reason provided.",
            styles["body_muted"],
        ))
        story.append(Spacer(1, 6))
        for i, entry in enumerate(history, 1):
            story.append(KeepTogether(_audit_entry_flowables(entry, i, styles)))
            story.append(Spacer(1, 10))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _append_session_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> None:
    story.append(Paragraph("01 · SESSION", styles["section"]))

    hyd_label = _equipment_label(project, record.get("hydrometer_equipment_id", ""))
    cyl_label = _equipment_label(project, record.get("sed_cylinder_equipment_id", ""))

    story.append(_kv_table([
        ("Project",                f"{project.code} — {project.name}"),
        ("Location",               project.location or "—"),
        ("Sample label",           sample.label),
        ("Sample alias",           sample.alias or "—"),
        ("Soil type",              record.get("soil_type", "—")),
        ("Technician",             record.get("technician", "—")),
        ("Saved at",               record.get("saved_at", "—")),
        ("Hydrometer",             hyd_label),
        ("Sedimentation cylinder", cyl_label),
    ]))


def _append_sample_data_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("02 · SAMPLE DATA", styles["section"]))

    md_method = inputs.get("Md_method", "")
    md_src = (
        "Companion water-content specimen"
        if md_method == "wc_companion"
        else "Direct measurement"
    )
    gs_src = (
        "SG record (cross-test pull)"
        if inputs.get("Gs_source") == "sg_record"
        else "Manual entry"
    )

    story.append(_kv_table([
        ("Hydrometer type",      results.get("hydrometer_type", "—")),
        ("Dry mass  Md",         _fmt_num(inputs.get("Md_g"), 2, "g")),
        ("Dry mass source",      md_src),
        ("Specific gravity  Gs", _fmt_num(inputs.get("Gs"), 4)),
        ("Gs source",            gs_src),
    ]))


def _append_readings_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("03 · READINGS", styles["section"]))

    result_readings = results.get("readings") or []
    input_readings = inputs.get("readings") or []

    # Build lookup for actual_entry_time by time_min
    late_map: dict[int, str] = {}
    for rd in input_readings:
        aet = rd.get("actual_entry_time")
        if aet:
            late_map[int(rd.get("time_min", 0))] = aet

    def _h(text: str) -> Paragraph:
        return Paragraph(text, styles["table_header"])

    def _c(text: str) -> Paragraph:
        return Paragraph(text, styles["table_cell"])

    # Columns: Time | T(°C) | r | rd_m | Hm(cm) | D(mm) | N(%)
    col_widths_in = [
        0.70 * inch,  # Time
        0.65 * inch,  # T(°C)
        0.90 * inch,  # r
        0.90 * inch,  # rd_m
        0.80 * inch,  # Hm(cm)
        0.90 * inch,  # D(mm)
        0.85 * inch,  # N(%)
    ]

    headers = [
        _h("Time"), _h("T (°C)"), _h("r"),
        _h("rd_m"), _h("Hm (cm)"), _h("D (mm)"), _h("N (%)"),
    ]
    data: list[list] = [headers]

    for rd in result_readings:
        t = int(rd.get("time_min", 0))
        late_mark = " *" if t in late_map else ""
        data.append([
            _c(_fmt_time(t) + late_mark),
            _c(_fmt_num(rd.get("temperature_c"), 1)),
            _c(_fmt_num(rd.get("r_reading"), 3)),
            _c(_fmt_num(rd.get("rd_m"), 5)),
            _c(_fmt_num(rd.get("Hm_cm"), 3)),
            _c(_fmt_num(rd.get("Dm_mm"), 4)),
            _c(_fmt_num(rd.get("Nm_pct"), 1)),
        ])

    tbl = Table(data, colWidths=col_widths_in, hAlign="LEFT")
    last = len(data) - 1
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), PAPER),
        ("LINEBELOW",     (0, 0), (-1, 0), 0.5, INK_SOFT),
        ("LINEBELOW",     (0, 1), (-1, last), 0.25, LINE),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING",   (0, 0), (-1, -1), 4),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)

    if late_map:
        story.append(Spacer(1, 4))
        late_lines = [
            f"  * {_fmt_time(t_min)}: actual entry at {aet}"
            for t_min, aet in sorted(late_map.items())
        ]
        story.append(Paragraph(
            "* Reading entered more than 10 s after scheduled time:<br/>"
            + "<br/>".join(late_lines),
            styles["table_note"],
        ))


def _append_particle_size_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("04 · PARTICLE-SIZE FRACTIONS  (USDA)", styles["section"]))

    pct_clay = results.get("pct_clay")
    pct_silt = results.get("pct_silt")
    pct_sand = results.get("pct_sand")
    usda = results.get("usda_class")

    if pct_clay is None:
        story.append(Paragraph(
            "Insufficient data range to interpolate USDA boundary diameters. "
            "Readings must span both the 0.002 mm (clay) and 0.050 mm (silt) boundaries.",
            styles["body_muted"],
        ))
        return

    rows: list[tuple[str, str]] = [
        ("Clay  (<0.002 mm)",             _fmt_num(pct_clay, 1, "%")),
        ("Silt  (0.002 – 0.050 mm)",      _fmt_num(pct_silt, 1, "%")),
        ("Sand  (>0.050 mm, hyd. range)", _fmt_num(pct_sand, 1, "%")),
        ("USDA texture class",            usda or "—"),
    ]
    story.append(_kv_table(rows, emphasis_last=True))

    if usda:
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"Classification: {usda}", styles["highlight"]))


# ---------------------------------------------------------------------------
# PSD chart section
# ---------------------------------------------------------------------------

def _append_psd_chart(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    readings = results.get("readings") or []
    if not readings:
        return

    Ds = [r["Dm_mm"] for r in readings if r.get("Dm_mm") is not None]
    Ns = [r["Nm_pct"] for r in readings if r.get("Nm_pct") is not None]
    if not Ds:
        return

    story.append(Paragraph("05 · GRAIN-SIZE DISTRIBUTION CURVE", styles["section"]))
    story.append(Spacer(1, 4))

    png_bytes = render_psd_png_bytes(hydro_Ds=Ds, hydro_Ns=Ns, width_in=6.5, height_in=3.2)
    img = Image(io.BytesIO(png_bytes), width=6.5 * inch, height=3.2 * inch)
    story.append(img)
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "X-axis: particle diameter (mm, log scale, coarser on left).  "
        "Y-axis: cumulative % finer by mass.  "
        "Computed per ASTM D7928-17 Stokes equation.",
        styles["table_note"],
    ))
    story.append(Spacer(1, 6))


# ---------------------------------------------------------------------------
# Equipment label helper
# ---------------------------------------------------------------------------

def _equipment_label(project: Project, eq_id: str) -> str:
    if not eq_id:
        return "—"
    for eq in project.equipment:
        if eq.id == eq_id:
            specs = eq.specs or {}
            parts = [eq.label]
            for key, prefix in (
                ("type", ""),
                ("serial_number", "S/N "),
                ("calibration_date", "cal "),
                ("Ac_cm2", "Ac = "),
            ):
                val = specs.get(key)
                if val:
                    suffix = " cm²" if key == "Ac_cm2" else ""
                    parts.append(f"{prefix}{val}{suffix}")
            return "   ·   ".join(parts)
    return eq_id


# ---------------------------------------------------------------------------
# Audit trail helpers
# ---------------------------------------------------------------------------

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

    rows: list[tuple[str, str]] = [
        ("Prev. technician", prev.get("technician", "—")),
    ]
    n_r = len(prev_results.get("readings") or [])
    if n_r:
        rows.append(("Prev. reading count", str(n_r)))
    for key, label in (
        ("pct_clay", "Prev. clay (%)"),
        ("pct_silt", "Prev. silt (%)"),
        ("pct_sand", "Prev. sand (%)"),
    ):
        v = prev_results.get(key)
        if v is not None:
            rows.append((label, _fmt_num(v, 1)))
    usda = prev_results.get("usda_class")
    if usda:
        rows.append(("Prev. USDA class", usda))

    if rows:
        flows.append(_kv_table(rows))
    return flows


# ---------------------------------------------------------------------------
# Common kv table
# ---------------------------------------------------------------------------

def _kv_table(
    rows: list[tuple[str, str]],
    *,
    emphasis_last: bool = False,
) -> Table:
    data = [[k, v] for k, v in rows]
    t = Table(data, colWidths=[2.6 * inch, 3.6 * inch], hAlign="LEFT")
    style = [
        ("FONTNAME",      (0, 0), (0, -1), "Courier"),
        ("FONTSIZE",      (0, 0), (0, -1), 9),
        ("TEXTCOLOR",     (0, 0), (0, -1), INK_SOFT),
        ("FONTNAME",      (1, 0), (1, -1), "Times-Roman"),
        ("FONTSIZE",      (1, 0), (1, -1), 10),
        ("TEXTCOLOR",     (1, 0), (1, -1), INK),
        ("LINEBELOW",     (0, 0), (-1, -1), 0.25, LINE),
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",   (0, 0), (-1, -1), 0),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 4),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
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


# ---------------------------------------------------------------------------
# Page decoration — GAIA header band + footer
# ---------------------------------------------------------------------------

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
    canvas.drawString(left, h - 0.34 * inch, "GAIA  ·  Hydrometer")

    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(right, h - 0.34 * inch, TEST_CODE)

    # Page number centered in footer
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()
