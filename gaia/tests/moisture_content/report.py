"""
Moisture Content (ASTM D2216) — PDF report generator.

One PDF per sample's MC record, saved under
    <workspace>/reports/moisture-content__<sample-label>.pdf

The layout mirrors the data-entry sections so a report reads like a
filled-out lab sheet: header, session info, raw masses, computed
results, any warnings, and an audit trail appendix when the record
has been edited.

ReportLab's Platypus ("page layout and typography using scripts")
handles flowable content — paragraphs, tables, spacers. We stick to
Platypus throughout so page breaks, text wrapping, and table
continuation all work without manual layout math.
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
from .protocol import TEST_CODE, MAX_OVEN_TEMP_C


# -----------------------------------------------------------------------------
# Palette — match the GAIA paper-journal aesthetic where it makes sense.
# ReportLab uses 0–1 RGB floats or named colors; we use HexColor().
# -----------------------------------------------------------------------------

PAPER       = colors.HexColor("#efe8d4")
PAPER_SOFT  = colors.HexColor("#f7f2e2")
INK         = colors.HexColor("#1c1a15")
INK_SOFT    = colors.HexColor("#6a6758")
INK_MUTED   = colors.HexColor("#8f8a76")
LINE        = colors.HexColor("#c9c0a6")
CLAY        = colors.HexColor("#a24518")
DANGER      = colors.HexColor("#8a1b1b")
MOSS        = colors.HexColor("#4d5f26")


# -----------------------------------------------------------------------------
# Path helpers
# -----------------------------------------------------------------------------

REPORT_PREFIX = "moisture-content"


def report_path(project: Project, sample_label: str) -> Path:
    """Absolute path for this sample's MC PDF."""
    return (
        _root_storage.project_path(project)
        / "reports"
        / f"{REPORT_PREFIX}__{sample_label}.pdf"
    )


# -----------------------------------------------------------------------------
# Formatting helpers
# -----------------------------------------------------------------------------

def _fmt_num(v: Any, decimals: int = 2, suffix: str = "") -> str:
    """Render a numeric value, or a long dash if missing."""
    if v is None or v == "":
        return "—"
    try:
        return f"{float(v):.{decimals}f}{(' ' + suffix) if suffix else ''}"
    except (TypeError, ValueError):
        return str(v)



def _styles() -> dict[str, ParagraphStyle]:
    """Centralized stylesheet so all paragraphs share typography."""
    base = getSampleStyleSheet()
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "eyebrow":    ps("mc_eyebrow",    fontSize=8,  textColor=colors.HexColor(muted), spaceAfter=6),
        "display":    ps("mc_display",    fontSize=20, fontName="Helvetica-Bold",
                         textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":       ps("mc_lede",       fontSize=10, textColor=colors.HexColor(muted),
                         leading=14, spaceAfter=14),
        "section":    ps("mc_section",    fontSize=9,  fontName="Helvetica-Bold",
                         textColor=colors.HexColor(bronze), spaceBefore=16, spaceAfter=6),
        "body":       ps("mc_body",       fontSize=9,  textColor=colors.HexColor(ink), spaceAfter=3),
        "body_muted": ps("mc_body_muted", fontSize=9,  textColor=colors.HexColor(muted), spaceAfter=3),
        "warning":    ps("mc_warning",    fontSize=8,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "audit":      ps("mc_audit",      fontSize=8,  fontName="Courier",
                         textColor=colors.HexColor(muted), leading=11, spaceAfter=3),
    }


# -----------------------------------------------------------------------------
# Generation
# -----------------------------------------------------------------------------

def generate_report(
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> Path:
    """Render the PDF for one MC record and return the output path.

    Overwrites any existing PDF at the target path. The caller owns
    ensuring `record` matches what's on disk — we don't re-read it.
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
        title=f"Moisture Content — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    styles = _styles()

    # ---- Top of first page ------------------------------------------------
    # GAIA wordmark is drawn as a header band on every page (see
    # _on_page). The story itself starts with the report's own eyebrow
    # and title, so the first-page content sits below that band.
    story.append(Paragraph(
        f"Project {project.code}",
        styles["eyebrow"],
    ))
    story.append(Paragraph(
        f"Moisture Content — {sample.label}",
        styles["display"],
    ))

    edit_count = len(record.get("edit_history") or [])
    meta_line = (
        f"<i>Project {project.code} · {project.name} · "
        f"Soil type: {record.get('soil_type', '—')}"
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
    story.append(Spacer(1, 8))

    # ---- Session ----------------------------------------------------------
    story.append(Paragraph("01 · SESSION", styles["section"]))
    story.append(_kv_table([
        ("Project", f"{project.code} — {project.name}"),
        ("Location", project.location or "—"),
        ("Sample label", sample.label),
        ("Sample alias", sample.alias or "—"),
        ("Soil type", record.get("soil_type", "—")),
        ("Technician", record.get("technician", "—")),
        ("Saved at", record.get("saved_at", "—")),
        ("Balance equipment id",
         record.get("balance_equipment_id") or "—"),
    ]))

    # ---- Inputs — raw measurements ---------------------------------------
    inputs = record.get("inputs", {})
    story.append(Paragraph("02 · MEASUREMENTS", styles["section"]))
    story.append(_kv_table([
        ("Tare mass (container empty)",
         _fmt_num(inputs.get("m_tare_g"), 2, "g")),
        ("Container + wet soil",
         _fmt_num(inputs.get("m_cws_g"), 2, "g")),
        ("Container + dry soil",
         _fmt_num(inputs.get("m_cds_g"), 2, "g")),
        ("Oven temperature",
         _fmt_num(inputs.get("oven_temp_c"), 1, "°C")),
        ("Drying start", inputs.get("drying_start", "—")),
        ("Drying end", inputs.get("drying_end", "—")),
    ]))

    # Protocol note on oven temp vs. soil type.
    # Note on oven-temp cap, expressed without referencing the protocol.
    soil_cap = MAX_OVEN_TEMP_C.get(record.get("soil_type", ""), 110.0)
    story.append(Paragraph(
        f"<i>Maximum oven temperature for "
        f"{record.get('soil_type', 'mineral')} soil: "
        f"≤ {soil_cap:.0f} °C.</i>",
        styles["body_muted"],
    ))

    # ---- Constant-mass verification --------------------------------------
    if inputs.get("m_cds_g_verify") not in (None, ""):
        story.append(Paragraph(
            "03 · CONSTANT-MASS VERIFICATION", styles["section"]
        ))
        results = record.get("results", {})
        # Δ value with an inline tolerance qualifier — "within" or
        # "exceeds" — so readers don't need the 0.1 % rule in their head.
        verified = results.get("constant_mass_verified")
        delta_pct = results.get("constant_mass_delta_pct")
        if isinstance(delta_pct, (int, float)) and verified is not None:
            qualifier = (
                "within 0.1 % tolerance"
                if verified else "exceeds 0.1 % tolerance"
            )
            delta_display = f"{delta_pct:.4f} %   ({qualifier})"
        else:
            delta_display = _fmt_num(delta_pct, 4, "%")
        story.append(_kv_table([
            ("Second dry weighing",
             _fmt_num(inputs.get("m_cds_g_verify"), 2, "g")),
            ("Δ between dry weighings", delta_display),
        ]))

    # ---- Volumetric inputs (if any) --------------------------------------
    geom = inputs.get("geometry")
    if isinstance(geom, dict) and geom.get("mode"):
        story.append(Paragraph(
            "04 · VOLUMETRIC INPUTS", styles["section"]
        ))
        mode_map = {
            "cylinder": "Cylinder — ID × height",
            "rectangular": "Rectangular — L × W × H",
            "known_volume": "Known volume (direct)",
        }
        rows: list[tuple[str, str]] = [
            ("Geometry mode", mode_map.get(geom["mode"], geom["mode"])),
        ]
        if geom["mode"] == "cylinder":
            rows += [
                ("Inner diameter",
                 _fmt_num(geom.get("ring_inner_diameter_cm"), 3, "cm")),
                ("Height",
                 _fmt_num(geom.get("ring_height_cm"), 3, "cm")),
            ]
        elif geom["mode"] == "rectangular":
            rows += [
                ("Length", _fmt_num(geom.get("ring_length_cm"), 3, "cm")),
                ("Width",  _fmt_num(geom.get("ring_width_cm"), 3, "cm")),
                ("Height", _fmt_num(geom.get("ring_height_cm"), 3, "cm")),
            ]
        elif geom["mode"] == "known_volume":
            rows.append((
                "Known volume",
                _fmt_num(geom.get("known_volume_ml"), 3, "mL"),
            ))
        story.append(_kv_table(rows))

    # ---- Results ----------------------------------------------------------
    story.append(Paragraph("05 · RESULTS", styles["section"]))
    results = record.get("results", {})

    primary_rows: list[tuple[str, str]] = [
        ("Mass of water (M_w)",
         _fmt_num(results.get("mass_water_g"), 2, "g")),
        ("Mass of dry soil (M_s)",
         _fmt_num(results.get("mass_dry_soil_g"), 2, "g")),
        ("Gravimetric water content (w)",
         _fmt_num(results.get("gravimetric_water_content_pct"), 2, "%")),
    ]
    story.append(_kv_table(primary_rows, emphasis_last=True))

    if results.get("dry_bulk_density_g_cm3") is not None:
        story.append(Spacer(1, 6))
        vol_rows: list[tuple[str, str]] = []
        if results.get("volume_cm3") is not None:
            vol_rows.append((
                "Specimen volume",
                _fmt_num(results.get("volume_cm3"), 3, "cm³"),
            ))
        if results.get("wet_bulk_density_g_cm3") is not None:
            vol_rows.append((
                "Wet bulk density (ρ_wet)",
                _fmt_num(results.get("wet_bulk_density_g_cm3"), 3, "g/cm³"),
            ))
        vol_rows.append((
            "Dry bulk density (ρ_d)",
            _fmt_num(results.get("dry_bulk_density_g_cm3"), 3, "g/cm³"),
        ))
        vol_rows.append((
            "Volumetric water content (θ_v)",
            _fmt_num(results.get("volumetric_water_content_pct"), 2, "%"),
        ))
        # Tag the source of bulk density so "measured via geometry"
        # vs "pulled from Density test" is unambiguous.
        src = results.get("bulk_density_source")
        if src:
            src_label = {
                "measured": "measured (geometry)",
                "from_density_test": "from Density test",
            }.get(src, src)
            vol_rows.append(("Bulk density source", src_label))
        story.append(_kv_table(vol_rows, emphasis_last=True))

    # ---- Warnings ---------------------------------------------------------
    warnings = results.get("warnings") or []
    if warnings:
        story.append(Spacer(1, 8))
        story.append(Paragraph("06 · WARNINGS", styles["section"]))
        for w in warnings:
            story.append(Paragraph(f"• {w}", styles["warning"]))

    # ---- Notes ------------------------------------------------------------
    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Spacer(1, 8))
        story.append(Paragraph("07 · NOTES", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    # ---- Audit trail appendix --------------------------------------------
    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph(
            "APPENDIX · AUDIT TRAIL", styles["section"]
        ))
        story.append(Paragraph(
            f"This record has been edited {len(history)} time(s). "
            "Each entry below captures the previous inputs, previous "
            "results, who made the change, and the reason provided.",
            styles["body_muted"],
        ))
        story.append(Spacer(1, 6))
        for i, entry in enumerate(history, 1):
            story.append(KeepTogether(_audit_entry_flowables(entry, i, styles)))
            story.append(Spacer(1, 10))

    # ---- Build ------------------------------------------------------------
    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# -----------------------------------------------------------------------------
# Helpers for specific flowable fragments
# -----------------------------------------------------------------------------

def _kv_table(
    rows: list[tuple[str, str]],
    *,
    emphasis_last: bool = False,
) -> Table:
    """Two-column key/value table used throughout the report.

    emphasis_last highlights the final row (used for the headline
    result like "Gravimetric water content") with a slightly bolder
    value and a separator above.
    """
    data = [[k, v] for k, v in rows]
    t = Table(
        data,
        colWidths=[2.6 * inch, 3.6 * inch],
        hAlign="LEFT",
    )
    style = [
        ("FONTNAME",   (0, 0), (0, -1), "Courier"),
        ("FONTSIZE",   (0, 0), (0, -1), 9),
        ("TEXTCOLOR",  (0, 0), (0, -1), INK_SOFT),
        ("FONTNAME",   (1, 0), (1, -1), "Times-Roman"),
        ("FONTSIZE",   (1, 0), (1, -1), 10),
        ("TEXTCOLOR",  (1, 0), (1, -1), INK),
        ("LINEBELOW",  (0, 0), (-1, -1), 0.25, LINE),
        ("VALIGN",     (0, 0), (-1, -1), "TOP"),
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


def _audit_entry_flowables(
    entry: dict[str, Any], index: int, styles: dict[str, ParagraphStyle]
) -> list:
    """Build the flowables for one audit-log entry."""
    flows: list = []
    header = (
        f"Edit #{index}  ·  {entry.get('edited_at', '—')}  ·  "
        f"by {entry.get('edited_by', '—')}"
    )
    flows.append(Paragraph(header, styles["audit"]))
    reason = entry.get("reason", "")
    if reason:
        flows.append(Paragraph(
            f"<i>Reason:</i> {reason}", styles["body"]
        ))

    prev_inputs = entry.get("previous_inputs") or {}
    prev_results = entry.get("previous_results") or {}
    # Show the before-values as a key/value table; keep it compact.
    rows: list[tuple[str, str]] = []
    # Masses first — the most common edit target.
    for key, label, d, suf in (
        ("m_tare_g", "Previous tare", 2, "g"),
        ("m_cws_g", "Previous container + wet", 2, "g"),
        ("m_cds_g", "Previous container + dry", 2, "g"),
        ("m_cds_g_verify", "Previous verification mass", 2, "g"),
        ("oven_temp_c", "Previous oven temp", 1, "°C"),
    ):
        if prev_inputs.get(key) not in (None, ""):
            rows.append((label, _fmt_num(prev_inputs.get(key), d, suf)))
    # Headline previous result.
    if prev_results.get("gravimetric_water_content_pct") is not None:
        rows.append((
            "Previous gravimetric w",
            _fmt_num(prev_results.get("gravimetric_water_content_pct"), 2, "%"),
        ))
    if prev_results.get("volumetric_water_content_pct") is not None:
        rows.append((
            "Previous volumetric θ_v",
            _fmt_num(prev_results.get("volumetric_water_content_pct"), 2, "%"),
        ))
    if rows:
        flows.append(_kv_table(rows))
    return flows


def _on_page(canvas, doc) -> None:
    """Header band + footer, painted on every page."""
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
    canvas.drawString(left, h - 0.34 * inch, "GAIA  ·  Moisture Content")

    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(right, h - 0.34 * inch, TEST_CODE)

    # Page number centered in footer
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()