"""
Density (ASTM D7263-21) — PDF report generator.

One PDF per sample's Density record, saved under
    <workspace>/reports/density__<sample-label>.pdf

Mirrors the MC report aesthetic: GAIA header band on every page,
numbered sections, key/value tables, audit appendix when edits exist.
Sections render conditionally based on `sections_included` and on
which results were actually computed — a record with only ρ_wet
produces a short report; a record with all five density values plus
relative density produces the full report.

Stands alone: does NOT require MC. If the dry-bulk pull failed (no
MC record), the ρ_d section shows a "pending" note instead of a value.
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
# Palette — same tokens as MC's report for consistency across all PDFs.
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

REPORT_PREFIX = "density"


def report_path(project: Project, sample_label: str) -> Path:
    """Absolute path for this sample's Density PDF."""
    return (
        _root_storage.project_path(project)
        / "reports"
        / f"{REPORT_PREFIX}__{sample_label}.pdf"
    )


# -----------------------------------------------------------------------------
# Formatting helpers
# -----------------------------------------------------------------------------

def _fmt_num(v: Any, decimals: int = 2, suffix: str = "") -> str:
    """Render a numeric value or em-dash if missing/invalid."""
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
        "eyebrow":    ps("dn_eyebrow",    fontSize=8,  textColor=colors.HexColor(muted), spaceAfter=6),
        "display":    ps("dn_display",    fontSize=20, fontName="Helvetica-Bold",
                         textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":       ps("dn_lede",       fontSize=10, textColor=colors.HexColor(muted),
                         leading=14, spaceAfter=14),
        "section":    ps("dn_section",    fontSize=9,  fontName="Helvetica-Bold",
                         textColor=colors.HexColor(bronze), spaceBefore=16, spaceAfter=6),
        "body":       ps("dn_body",       fontSize=9,  textColor=colors.HexColor(ink), spaceAfter=3),
        "body_muted": ps("dn_body_muted", fontSize=9,  textColor=colors.HexColor(muted), spaceAfter=3),
        "warning":    ps("dn_warning",    fontSize=8,  textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
        "audit":      ps("dn_audit",      fontSize=8,  fontName="Courier",
                         textColor=colors.HexColor(muted), leading=11, spaceAfter=3),
        "pending":    ps("dn_pending",    fontSize=9,  fontName="Helvetica",
                         textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
    }


# -----------------------------------------------------------------------------
# Main entry point
# -----------------------------------------------------------------------------

def generate_report(
    project: Project,
    sample: Sample,
    record: dict[str, Any],
) -> Path:
    """Render the Density PDF for one record and return its path.

    Overwrites any existing PDF at the same location. Caller is
    responsible for ensuring `record` matches what's persisted on disk.
    """
    out = report_path(project, sample.label)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        # topMargin leaves room for the header band painted by _on_page.
        topMargin=1.0 * inch,
        bottomMargin=0.7 * inch,
        title=f"Density — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    styles = _styles()
    inputs = record.get("inputs", {})
    results = record.get("results", {})
    sections_included = record.get("sections_included") or ["wet_bulk"]

    # ---- Title block ----------------------------------------------------
    story.append(Paragraph(f"Project {project.code}", styles["eyebrow"]))
    story.append(Paragraph(
        f"Density — {sample.label}", styles["display"],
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

    # ---- 01 · SESSION ---------------------------------------------------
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

    # ---- 02 · WET BULK -------------------------------------------------
    _append_wet_bulk_section(story, styles, inputs, results)

    # ---- 03 · DRY BULK -------------------------------------------------
    _append_dry_bulk_section(story, styles, results)

    # ---- 04 · MAX DENSITY (if included) --------------------------------
    if "max_density" in sections_included:
        _append_max_density_section(
            story, styles, inputs, results, record,
        )

    # ---- 05 · MIN DENSITY (if included) --------------------------------
    if "min_density" in sections_included:
        _append_min_density_section(
            story, styles, inputs, results, record,
        )

    # ---- 06 · THEORETICAL MAX (if included) ----------------------------
    if "tmax" in sections_included:
        _append_tmax_section(story, styles, results)

    # ---- 07 · RELATIVE DENSITY (if computed) ---------------------------
    dr = results.get("relative_density_pct")
    if isinstance(dr, (int, float)):
        _append_relative_density_section(story, styles, results)

    # ---- 08 · WARNINGS --------------------------------------------------
    warnings = results.get("warnings") or []
    if warnings:
        story.append(Paragraph("08 · WARNINGS", styles["section"]))
        for w in warnings:
            story.append(Paragraph(f"• {w}", styles["warning"]))

    # ---- 09 · NOTES -----------------------------------------------------
    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("09 · NOTES", styles["section"]))
        story.append(Paragraph(notes, styles["body"]))

    # ---- Audit trail appendix ------------------------------------------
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

def _append_wet_bulk_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph("02 · WET BULK DENSITY  (ρ_wet)", styles["section"]))
    wet = inputs.get("wet_bulk") or {}
    geom = wet.get("geometry") or {}
    mode = geom.get("mode")
    mode_label = {
        "cylinder": "Cylinder — ID × height",
        "rectangular": "Rectangular — L × W × H",
        "known_volume": "Known volume (direct)",
    }.get(mode, mode or "—")

    if wet.get("source") == "mc_record":
        rows_mc: list[tuple[str, str]] = [
            ("Sub-specimen label", _fmt_text(wet.get("sub_specimen_label"))),
            ("Source", "Moisture Content record (measured volume)"),
            ("Equation", "ρ_wet = M_wet / V ,  ρ_d = M_dry / V"),
            ("Specimen volume (MC)",
             _fmt_num(results.get("wet_specimen_volume_cm3"), 3, "cm³")),
            ("Volumetric water content θv (MC)",
             _fmt_num((wet.get("mc_values") or {}).get(
                 "volumetric_water_content_pct"), 2, "%")),
            ("Wet bulk density (ρ_wet)",
             _fmt_num(results.get("wet_bulk_density_g_cm3"), 3, "g/cm³")),
        ]
        story.append(_kv_table(rows_mc, emphasis_last=True))
        return

    rows: list[tuple[str, str]] = [
        ("Sub-specimen label", _fmt_text(wet.get("sub_specimen_label"))),
        ("Ring mass (empty)",
         _fmt_num(wet.get("ring_mass_empty_g"), 2, "g")),
        ("Ring + wet soil",
         _fmt_num(wet.get("ring_plus_wet_soil_g"), 2, "g")),
        ("Mass of wet soil",
         _fmt_num(results.get("mass_wet_soil_g"), 2, "g")),
        ("Ring geometry", mode_label),
    ]
    if mode == "cylinder":
        rows.append((
            "Inner diameter",
            _fmt_num(geom.get("ring_inner_diameter_cm"), 3, "cm"),
        ))
        rows.append((
            "Height",
            _fmt_num(geom.get("ring_height_cm"), 3, "cm"),
        ))
    elif mode == "rectangular":
        rows.append(("Length", _fmt_num(geom.get("ring_length_cm"), 3, "cm")))
        rows.append(("Width",  _fmt_num(geom.get("ring_width_cm"), 3, "cm")))
        rows.append(("Height", _fmt_num(geom.get("ring_height_cm"), 3, "cm")))
    elif mode == "known_volume":
        rows.append((
            "Known volume",
            _fmt_num(geom.get("known_volume_ml"), 3, "mL"),
        ))
    rows.append((
        "Specimen volume",
        _fmt_num(results.get("wet_specimen_volume_cm3"), 3, "cm³"),
    ))
    rows.append((
        "Wet bulk density (ρ_wet)",
        _fmt_num(results.get("wet_bulk_density_g_cm3"), 3, "g/cm³"),
    ))
    story.append(_kv_table(rows, emphasis_last=True))


def _append_dry_bulk_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    """Dry bulk density — pulled from MC. If MC missing, surface that
    fact instead of just leaving the value blank.
    """
    story.append(Paragraph("03 · DRY BULK DENSITY  (ρ_d)", styles["section"]))
    rd = results.get("dry_bulk_density_g_cm3")
    if rd is None:
        story.append(Paragraph(
            "<b>Pending</b> — Moisture Content has not yet been "
            "recorded for this sample. Once an MC record exists, "
            "re-open this Density record to populate ρ_d. The wet "
            "bulk density above is unaffected.",
            styles["pending"],
        ))
        return

    rows = [
        ("Gravimetric water content (w)",
         _fmt_num(results.get("w_used_pct"), 2, "%")),
        ("w source", "Moisture Content record"
            if results.get("w_source") == "mc_record" else "—"),
        ("Dry bulk density (ρ_d)",
         _fmt_num(rd, 3, "g/cm³")),
    ]
    if results.get("bulk_density_source") == "mc_record":
        rows[2] = ("Dry bulk density (ρ_d)",
                   _fmt_num(rd, 3, "g/cm³") + "  (from MC record)")
    story.append(_kv_table(rows, emphasis_last=True))

    if results.get("specimen_saturated"):
        n = results.get("porosity")
        rows_n = [
            ("Wet specimen state", "100 % saturated (S = 1) — marked by user"),
            ("Equation", "n = (ρ_wet − ρ_d) / ρ_w ;  e = n / (1 − n)"),
            ("Water density ρ_w", "0.99821 g/cm³ (20 °C)"),
            ("Void ratio (e)", _fmt_num(results.get("void_ratio"), 4)),
            ("Porosity (n)", _fmt_num(n, 4) if n is not None
                             else "Not computed — see warnings"),
        ]
        story.append(_kv_table(rows_n, emphasis_last=True))


def _append_max_density_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
    record: dict[str, Any],
) -> None:
    story.append(Paragraph(
        "04 · MAXIMUM DRY DENSITY  (ρ_d,max — D4253)",
        styles["section"],
    ))
    section = inputs.get("max_density") or {}
    # Accept both legacy ml and current cm3 keys.
    mold_volume = (
        section.get("mold_volume_cm3")
        if section.get("mold_volume_cm3") is not None
        else section.get("mold_volume_ml")
    )
    rows = [
        ("Sub-specimen label",
         _fmt_text(section.get("sub_specimen_label"))),
        ("Vibratory mold equipment id",
         record.get("max_mold_equipment_id") or "—"),
        ("Mold volume (this run)",
         _fmt_num(mold_volume, 3, "cm³")),
        ("Mold mass (empty)",
         _fmt_num(section.get("mold_mass_empty_g"), 2, "g")),
        ("Mold + compacted dry soil",
         _fmt_num(section.get("mass_mold_plus_dry_soil_g"), 2, "g")),
        ("Mass of compacted dry soil",
         _fmt_num(results.get("max_specimen_dry_mass_g"), 2, "g")),
        ("ρ_d,max",
         _fmt_num(results.get("max_dry_bulk_density_g_cm3"), 3, "g/cm³")),
    ]
    story.append(_kv_table(rows, emphasis_last=True))


def _append_min_density_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    inputs: dict[str, Any],
    results: dict[str, Any],
    record: dict[str, Any],
) -> None:
    story.append(Paragraph(
        "05 · MINIMUM DRY DENSITY  (ρ_d,min — D4254)",
        styles["section"],
    ))
    section = inputs.get("min_density") or {}
    mold_volume = (
        section.get("mold_volume_cm3")
        if section.get("mold_volume_cm3") is not None
        else section.get("mold_volume_ml")
    )

    source_label = {
        "same_as_max": "Same mold as the max-density section",
        "custom": "Custom mold (entered inline)",
    }.get(record.get("min_mold_source", ""), "—")

    rows = [
        ("Sub-specimen label",
         _fmt_text(section.get("sub_specimen_label"))),
        ("Mold source", source_label),
        ("Mold volume",
         _fmt_num(mold_volume, 3, "cm³")),
        ("Mold mass (empty)",
         _fmt_num(section.get("mold_mass_empty_g"), 2, "g")),
        ("Mold + loosely-placed dry soil",
         _fmt_num(section.get("mass_mold_plus_loose_soil_g"), 2, "g")),
        ("Mass of loose dry soil",
         _fmt_num(results.get("min_specimen_dry_mass_g"), 2, "g")),
        ("ρ_d,min",
         _fmt_num(results.get("min_dry_bulk_density_g_cm3"), 3, "g/cm³")),
    ]
    story.append(_kv_table(rows, emphasis_last=True))


def _append_tmax_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph(
        "06 · THEORETICAL MAXIMUM DRY DENSITY  (ρ_d,tmax)",
        styles["section"],
    ))
    tmax = results.get("theoretical_max_dry_density_g_cm3")
    if tmax is None:
        story.append(Paragraph(
            "<b>Pending</b> — Specific Gravity has not yet been "
            "recorded for this sample. ρ_d,tmax will populate once an "
            "SG record exists.",
            styles["pending"],
        ))
        return

    rows = [
        ("Specific gravity (Gs)",
         _fmt_num(results.get("gs_used"), 4)),
        ("Gs source", "Specific Gravity record"
            if results.get("gs_source") == "sg_record" else "—"),
        ("Theoretical max dry density (ρ_d,tmax)",
         _fmt_num(tmax, 3, "g/cm³")),
    ]
    story.append(_kv_table(rows, emphasis_last=True))


def _append_relative_density_section(
    story: list,
    styles: dict[str, ParagraphStyle],
    results: dict[str, Any],
) -> None:
    story.append(Paragraph(
        "07 · RELATIVE DENSITY  (Dr)",
        styles["section"],
    ))
    story.append(_kv_table([
        ("ρ_d",
         _fmt_num(results.get("dry_bulk_density_g_cm3"), 3, "g/cm³")),
        ("ρ_d,min",
         _fmt_num(results.get("min_dry_bulk_density_g_cm3"), 3, "g/cm³")),
        ("ρ_d,max",
         _fmt_num(results.get("max_dry_bulk_density_g_cm3"), 3, "g/cm³")),
        ("Relative density (Dr)",
         _fmt_num(results.get("relative_density_pct"), 1, "%")),
    ], emphasis_last=True))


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
        flows.append(Paragraph(
            f"<i>Reason:</i> {reason}", styles["body"]
        ))

    prev_inputs = entry.get("previous_inputs") or {}
    prev_results = entry.get("previous_results") or {}

    # Surface a compact "before" view — only fields likely to change.
    rows: list[tuple[str, str]] = []
    wb = prev_inputs.get("wet_bulk") or {}
    if wb.get("ring_mass_empty_g") is not None:
        rows.append((
            "Prev. ring empty",
            _fmt_num(wb.get("ring_mass_empty_g"), 2, "g"),
        ))
    if wb.get("ring_plus_wet_soil_g") is not None:
        rows.append((
            "Prev. ring + wet",
            _fmt_num(wb.get("ring_plus_wet_soil_g"), 2, "g"),
        ))
    if prev_results.get("wet_bulk_density_g_cm3") is not None:
        rows.append((
            "Prev. ρ_wet",
            _fmt_num(prev_results.get("wet_bulk_density_g_cm3"), 3, "g/cm³"),
        ))
    if prev_results.get("dry_bulk_density_g_cm3") is not None:
        rows.append((
            "Prev. ρ_d",
            _fmt_num(prev_results.get("dry_bulk_density_g_cm3"), 3, "g/cm³"),
        ))
    if prev_results.get("max_dry_bulk_density_g_cm3") is not None:
        rows.append((
            "Prev. ρ_d,max",
            _fmt_num(prev_results.get("max_dry_bulk_density_g_cm3"), 3, "g/cm³"),
        ))
    if prev_results.get("min_dry_bulk_density_g_cm3") is not None:
        rows.append((
            "Prev. ρ_d,min",
            _fmt_num(prev_results.get("min_dry_bulk_density_g_cm3"), 3, "g/cm³"),
        ))
    if prev_results.get("relative_density_pct") is not None:
        rows.append((
            "Prev. Dr",
            _fmt_num(prev_results.get("relative_density_pct"), 1, "%"),
        ))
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
    """Key/value table used throughout the report. `emphasis_last`
    highlights the bottom row (the headline result of that section)
    with a separator and bolder value."""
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
    canvas.drawString(left, h - 0.34 * inch, "GAIA  ·  Density")

    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(right, h - 0.34 * inch, TEST_CODE)

    # Page number centered in footer
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()