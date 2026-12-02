"""
Laser PSA — PDF report generator.

Output: <workspace>/projects/<project_id>/reports/laser_psa__<sample-label>.pdf

Sections:
  01 · SESSION          — project, sample, technician, source files
  02 · GRAIN SIZE       — D-values table, Cu/Cc/sorting, USDA fractions
  03 · HYDRAULIC        — porosity, void ratio, k estimates (omitted if not available)
  04 · NOTES            — omitted when empty
  APPENDIX              — audit trail (omitted when no edits)
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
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
from ...ui.psd_chart import render_psd_png_bytes
from .protocol import TEST_CODE, HAZEN_C_H, TERZAGHI_C_S, KC_MU

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------

PAPER    = colors.HexColor("#efe8d4")
INK      = colors.HexColor("#1c1a15")
INK_SOFT = colors.HexColor("#6a6758")
INK_MUTED= colors.HexColor("#8f8a76")
LINE     = colors.HexColor("#c9c0a6")
CLAY_COL = colors.HexColor("#a24518")

REPORT_PREFIX = "laser_psa"


def report_path(project: Project, sample_label: str) -> Path:
    return (
        _root_storage.project_path(project)
        / "reports"
        / f"{REPORT_PREFIX}__{sample_label}.pdf"
    )


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "eyebrow":      ps("lp_eyebrow",      fontSize=8,  textColor=colors.HexColor(muted), spaceAfter=6),
        "display":      ps("lp_display",      fontSize=20, fontName="Helvetica-Bold",
                           textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":         ps("lp_lede",         fontSize=10, textColor=colors.HexColor(muted),
                           leading=14, spaceAfter=14),
        "section":      ps("lp_section",      fontSize=9,  fontName="Helvetica-Bold",
                           textColor=colors.HexColor(bronze), spaceBefore=16, spaceAfter=6),
        "body":         ps("lp_body",         fontSize=9,  textColor=colors.HexColor(ink), spaceAfter=3),
        "body_muted":   ps("lp_body_muted",   fontSize=9,  textColor=colors.HexColor(muted), spaceAfter=3),
        "warning":      ps("lp_warning",      fontSize=8,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "audit":        ps("lp_audit",        fontSize=8,  fontName="Courier",
                           textColor=colors.HexColor(muted), leading=11, spaceAfter=3),
        "table_header": ps("lp_table_header", fontSize=8,  fontName="Courier-Bold",
                           textColor=colors.HexColor(ink), leading=10),
        "table_cell":   ps("lp_table_cell",   fontSize=9,  textColor=colors.HexColor(ink), leading=11),
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def generate_report(
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> Path:
    out = report_path(project, sample.label)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=1.0 * inch,
        bottomMargin=0.7 * inch,
        title=f"Laser PSA — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    styles = _styles()
    inputs  = record.get("inputs", {})
    results = record.get("results", {})

    # ---- Title block ---------------------------------------------------
    story.append(Paragraph(f"Project {project.code}", styles["eyebrow"]))
    story.append(Paragraph(f"Laser PSA — {sample.label}", styles["display"]))
    edit_count = len(record.get("edit_history") or [])
    lede_parts = [project.name]
    if sample.alias:
        lede_parts.append(f"Alias: {sample.alias}")
    if edit_count:
        lede_parts.append(f"{edit_count} edit(s) on record")
    story.append(Paragraph(f"<i>{' · '.join(lede_parts)}</i>", styles["lede"]))
    if edit_count:
        story.append(Paragraph(
            f"This record was edited {edit_count} time(s). "
            "See the audit trail at the end of this report.",
            styles["warning"],
        ))
    story.append(Spacer(1, 6))

    # ---- 01 SESSION ----------------------------------------------------
    story.append(Paragraph("01 · SESSION", styles["section"]))
    file_list = inputs.get("files") or []
    file_names = ", ".join(f.get("filename", "?") for f in file_list) or "—"
    story.append(_kv_table([
        ("Project",      f"{project.code} — {project.name}"),
        ("Location",     project.location or "—"),
        ("Sample label", sample.label),
        ("Sample alias", sample.alias or "—"),
        ("Technician",   record.get("technician", "—")),
        ("Saved at",     record.get("saved_at", "—")),
        ("Source files", f"{len(file_list)} file(s): {file_names}"),
    ]))

    # ---- 02 GRAIN SIZE -------------------------------------------------
    story.append(Paragraph("02 · GRAIN SIZE", styles["section"]))
    _append_grain_size(story, styles, results)

    # ---- 03 PSD CURVE --------------------------------------------------
    story.append(Paragraph("03 · GRAIN-SIZE DISTRIBUTION CURVE", styles["section"]))
    _append_psd_chart_laser(story, styles, results)

    # ---- 04 HYDRAULIC --------------------------------------------------
    porosity = results.get("porosity")
    section_offset = 4
    if porosity is not None:
        story.append(Paragraph("04 · HYDRAULIC PROPERTIES  (estimated)", styles["section"]))
        _append_hydraulic(story, styles, results)
        section_offset = 5

    # ---- NOTES ---------------------------------------------------------
    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph(f"0{section_offset} · NOTES", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    # ---- Audit appendix ------------------------------------------------
    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · AUDIT TRAIL", styles["section"]))
        story.append(Paragraph(
            f"This record has been edited {len(history)} time(s).",
            styles["body_muted"],
        ))
        story.append(Spacer(1, 6))
        for i, entry in enumerate(history, 1):
            story.append(KeepTogether(_audit_flowables(entry, i, styles)))
            story.append(Spacer(1, 10))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _append_psd_chart_laser(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    """Build a PSD curve from laser d-value percentiles and embed as a chart."""
    d_values = results.get("d_values") or {}
    _PERCENTILES = [3, 10, 16, 25, 30, 50, 60, 75, 84, 90, 97]
    points: list[tuple[float, float]] = []
    for p in _PERCENTILES:
        v = d_values.get(str(p))
        if v is None:
            v = d_values.get(p)
        if v is not None and float(v) > 0:
            points.append((float(v) / 1000.0, float(p)))  # µm → mm, percentile = % passing

    if not points:
        story.append(Paragraph(
            "Grain-size curve not available — d-value data missing.",
            styles["body_muted"],
        ))
        story.append(Spacer(1, 6))
        return

    points.sort(key=lambda t: t[0])
    laser_Ds = [t[0] for t in points]
    laser_Ns = [t[1] for t in points]

    png = render_psd_png_bytes(
        hydro_Ds=laser_Ds,
        hydro_Ns=laser_Ns,
        width_in=6.5,
        height_in=3.0,
    )
    story.append(Image(io.BytesIO(png), width=6.5 * inch, height=3.0 * inch))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "Brown circles: laser diffraction percentile d-values (D3–D97).  "
        "X-axis: particle diameter (mm, log scale, coarser on left).  "
        "Y-axis: cumulative % finer by mass.",
        styles["body_muted"],
    ))
    story.append(Spacer(1, 6))


def _append_grain_size(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    d_values = results.get("d_values") or {}

    def dv(p: int) -> str:
        v = d_values.get(str(p)) if str(p) in d_values else d_values.get(p)
        return f"{v:.2f}" if v is not None else "—"

    def h(t: str) -> Paragraph:
        return Paragraph(t, styles["table_header"])

    def c(t: str) -> Paragraph:
        return Paragraph(t, styles["table_cell"])

    d_rows = [
        [h("Percentile"), h("D (µm)"), h("Percentile"), h("D (µm)")],
        [c("D3"),  c(dv(3)),  c("D10"), c(dv(10))],
        [c("D16"), c(dv(16)), c("D25"), c(dv(25))],
        [c("D30"), c(dv(30)), c("D50"), c(dv(50))],
        [c("D60"), c(dv(60)), c("D75"), c(dv(75))],
        [c("D84"), c(dv(84)), c("D90"), c(dv(90))],
        [c("D97"), c(dv(97)), c(""),    c("")],
    ]
    cw = [1.3 * inch] * 4
    tbl = Table(d_rows, colWidths=cw, hAlign="LEFT")
    last = len(d_rows) - 1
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
    story.append(Spacer(1, 8))

    def fv(key: str, dec: int = 3, sfx: str = "") -> str:
        v = results.get(key)
        return (f"{v:.{dec}f}" + sfx) if v is not None else "—"

    story.append(_kv_table([
        ("Cu  (D60 / D10)",          fv("cu", 2)),
        ("Cc  (D30² / (D10·D60))",   fv("cc", 3)),
        ("Sorting σ  (D84−D16) / 2", fv("sorting", 1, " µm")),
        ("Clay  (<2 µm)",            fv("pct_clay", 1, " %")),
        ("Silt  (2–50 µm)",          fv("pct_silt", 1, " %")),
        ("Sand  (>50 µm)",           fv("pct_sand", 1, " %")),
    ]))

    for w in (results.get("warnings") or []):
        story.append(Paragraph(f"Warning: {w}", styles["warning"]))


def _append_hydraulic(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    def sci(key: str, unit: str) -> str:
        v = results.get(key)
        return (f"{v:.3e} {unit}") if v is not None else "—"

    def fv(key: str, dec: int = 4) -> str:
        v = results.get(key)
        return f"{v:.{dec}f}" if v is not None else "—"

    rho_d     = results.get("rho_d_used")
    gs        = results.get("gs_used")
    gs_source = results.get("gs_source", "sg_record")
    gs_label  = (
        "Gs  (estimated — SG test recommended)"
        if gs_source == "manual_estimate"
        else "Gs  (specific gravity)"
    )

    story.append(_kv_table([
        ("ρ_d  (dry bulk density)", f"{rho_d:.3f} g/cm³" if rho_d else "—"),
        (gs_label,                  f"{gs:.4f}" if gs else "—"),
        ("Porosity  n",             fv("porosity")),
        ("Void ratio  e",           fv("void_ratio")),
        ("k  Kozeny-Carman",        sci("k_kozeny_carman_cm_s", "cm/s")),
        ("k  Hazen",                sci("k_hazen_m_s",          "m/s")),
        ("k  Terzaghi",             sci("k_terzaghi_cm_s",      "cm/s")),
    ]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"Hazen: k = {HAZEN_C_H} × D10[mm]²  (m/s).   "
        f"Terzaghi: k = {TERZAGHI_C_S} × e³/(1+e) × D10[cm]²  (cm/s, C_S rounded grains).   "
        f"Kozeny-Carman: mu = {KC_MU} g/(cm·s) at 20 °C.",
        styles["body_muted"],
    ))


def _audit_flowables(
    entry: dict[str, Any], index: int, styles: dict[str, ParagraphStyle],
) -> list:
    flows: list = []
    flows.append(Paragraph(
        f"Edit #{index}  ·  {entry.get('edited_at', '—')}  ·  "
        f"by {entry.get('edited_by', '—')}",
        styles["audit"],
    ))
    reason = entry.get("reason", "")
    if reason:
        flows.append(Paragraph(f"<i>Reason:</i> {reason}", styles["body"]))
    prev_res = (entry.get("previous") or {}).get("results") or {}
    rows = []
    for key, label in (
        ("pct_clay", "Prev. clay (%)"),
        ("pct_silt", "Prev. silt (%)"),
        ("pct_sand", "Prev. sand (%)"),
        ("porosity", "Prev. porosity"),
    ):
        v = prev_res.get(key)
        if v is not None:
            rows.append((label, f"{v:.2f}"))
    if rows:
        flows.append(_kv_table(rows))
    return flows


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _kv_table(rows: list[tuple[str, str]], *, emphasis_last: bool = False) -> Table:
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
    canvas.drawString(left, h - 0.34 * inch, "GAIA  ·  Laser PSA")

    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(right, h - 0.34 * inch, TEST_CODE)

    # Page number centered in footer
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()
