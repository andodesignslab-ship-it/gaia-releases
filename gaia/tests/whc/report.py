"""
Water Holding Capacity — PDF report generator.

Sections:
  01 · SESSION     — project, technician, date, sample, soil type
  02 · REPLICATES  — table: Rep | Soil (g) | V1 (mL) | V2 (mL) | V retained | WHC % | 60% WHC %
  03 · RESULTS     — mean WHC, std dev (when > 1 rep), 60% WHC
  04 · NOTES       — omitted when empty
  APPENDIX         — audit trail (omitted when no edits)

No matplotlib — WHC has no chart.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
    Spacer, Table, TableStyle,
)

from ...models import Project, Sample
from ... import storage as _root_storage
from .protocol import ASTM_REF, TEST_CODE

TEST_NAME     = "Water Holding Capacity"
REPORT_PREFIX = "whc"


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
    base   = getSampleStyleSheet()
    cream  = "#faf8f5"
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "whc_eyebrow":    ps("whc_eyebrow",    fontSize=8,  textColor=colors.HexColor(muted),
                              spaceAfter=6),
        "whc_display":    ps("whc_display",    fontSize=20, fontName="Helvetica-Bold",
                              textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "whc_lede":       ps("whc_lede",       fontSize=10, textColor=colors.HexColor(muted),
                              leading=14, spaceAfter=14),
        "whc_section":    ps("whc_section",    fontSize=9,  fontName="Helvetica-Bold",
                              textColor=colors.HexColor(bronze),
                              spaceBefore=16, spaceAfter=6),
        "whc_body":       ps("whc_body",       fontSize=9,  textColor=colors.HexColor(ink),
                              spaceAfter=3),
        "whc_body_muted": ps("whc_body_muted", fontSize=9,  textColor=colors.HexColor(muted),
                              spaceAfter=3),
        "whc_table_note": ps("whc_table_note", fontSize=7,  textColor=colors.HexColor(muted),
                              spaceAfter=2),
    }


# ---------------------------------------------------------------------------
# Page template (header bar + footer page number)
# ---------------------------------------------------------------------------

def _on_page(canvas, doc) -> None:
    canvas.saveState()
    w, h = LETTER
    # Header bar
    canvas.setFillColor(colors.HexColor("#3a3028"))
    canvas.rect(0, h - 0.55 * inch, w, 0.55 * inch, fill=1, stroke=0)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.setFillColor(colors.HexColor("#faf8f5"))
    canvas.drawString(0.75 * inch, h - 0.34 * inch, f"GAIA  ·  {TEST_NAME}")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(w - 0.75 * inch, h - 0.34 * inch, TEST_CODE)
    # Footer page number
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {doc.page}")
    canvas.restoreState()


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
        title=f"{TEST_NAME} — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    st      = _styles()
    inputs  = record.get("inputs",  {})
    results = record.get("results", {})

    # Title block
    edit_count = len(record.get("edit_history") or [])
    story.append(Paragraph(f"Project {project.code}", st["whc_eyebrow"]))
    story.append(Paragraph(f"{TEST_NAME} — {sample.label}", st["whc_display"]))
    story.append(Paragraph(
        f"<i>{project.name} · {ASTM_REF} · {(record.get('saved_at') or '—')[:10]}"
        f" · {record.get('technician', '—')}"
        + (f" · {edit_count} edit(s) on record" if edit_count else "")
        + "</i>",
        st["whc_lede"],
    ))
    story.append(Spacer(1, 6))

    _append_session(story, st, project, sample, record)
    _append_replicates(story, st, results)
    _append_results(story, st, results)

    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("04 · NOTES", st["whc_section"]))
        story.append(Paragraph(notes, st["whc_body"]))

    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · AUDIT TRAIL", st["whc_section"]))
        for i, entry in enumerate(history, 1):
            story.append(KeepTogether(_audit_flowables(entry, i, st)))
            story.append(Spacer(1, 10))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _append_session(
    story: list,
    st: dict,
    project: Project,
    sample: Sample,
    record: dict,
) -> None:
    story.append(Paragraph("01 · SESSION", st["whc_section"]))
    rows = [
        ("Project",     f"{project.code} — {project.name}"),
        ("Technician",  record.get("technician", "—")),
        ("Date",        (record.get("saved_at") or "—")[:19]),
        ("Sample",      sample.label),
        ("Soil type",   record.get("soil_type", "—")),
        ("Method",      ASTM_REF),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 6))


def _append_replicates(story: list, st: dict, results: dict) -> None:
    story.append(Paragraph("02 · REPLICATES", st["whc_section"]))

    reps = results.get("replicates") or []
    if not reps:
        story.append(Paragraph("No replicate data found.", st["whc_body_muted"]))
        story.append(Spacer(1, 6))
        return

    header = [
        "Rep", "Soil (g)", "V1 (mL)", "V2 (mL)",
        "V retained\n(mL)", "WHC (%)", "60% WHC\n(%)",
    ]
    tbl_data = [header]
    for r in reps:
        tbl_data.append([
            str(r.get("rep_id", "—")),
            f"{r.get('soil_g', 0):.2f}",
            f"{r.get('v1_ml', 0):.2f}",
            f"{r.get('v2_ml', 0):.2f}",
            f"{r.get('v_retained_ml', 0):.2f}",
            f"{r.get('whc_pct', 0):.2f}",
            f"{r.get('whc_60_pct', 0):.2f}",
        ])

    bronze = colors.HexColor("#7b6b4a")
    cream  = colors.HexColor("#faf8f5")

    col_w = [
        0.45 * inch, 0.85 * inch, 0.85 * inch, 0.85 * inch,
        0.95 * inch, 0.80 * inch, 0.85 * inch,
    ]
    tbl = Table(tbl_data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        # Header row
        ("BACKGROUND",    (0, 0), (-1, 0), bronze),
        ("TEXTCOLOR",     (0, 0), (-1, 0), cream),
        ("FONTNAME",      (0, 0), (-1, 0), "Courier-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0), 8),
        # Data rows
        ("FONTNAME",      (0, 1), (-1, -1), "Courier"),
        ("FONTSIZE",      (0, 1), (-1, -1), 9),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1),
         [colors.HexColor("#faf8f5"), colors.HexColor("#f0ede8")]),
        ("GRID",          (0, 0), (-1, -1), 0.4, colors.HexColor("#c9c0a6")),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 6))


def _append_results(story: list, st: dict, results: dict) -> None:
    story.append(Paragraph("03 · RESULTS", st["whc_section"]))

    mean_whc = results.get("mean_whc_pct")
    std_whc  = results.get("std_whc_pct")
    whc_60   = results.get("whc_60_pct")

    def _fmt(v: Any) -> str:
        if v is None:
            return "—"
        try:
            return f"{float(v):.2f} %"
        except (TypeError, ValueError):
            return str(v)

    rows = [
        ("Mean WHC (%)",                _fmt(mean_whc)),
        ("Std dev (%)",                 _fmt(std_whc) if std_whc is not None else "— (single replicate)"),
        ("60% WHC (%) — incubation target", _fmt(whc_60)),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 6))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _kv_table(rows: list[tuple[str, str]]) -> Table:
    bronze = colors.HexColor("#7b6b4a")
    cream  = colors.HexColor("#faf8f5")
    ink    = colors.HexColor("#2a2218")
    tbl = Table(
        [[
            Paragraph(k, ParagraphStyle("whc_k", fontName="Helvetica-Bold",
                                        fontSize=8, textColor=bronze)),
            Paragraph(v, ParagraphStyle("whc_v", fontSize=8, textColor=ink)),
        ] for k, v in rows],
        colWidths=[2.5 * inch, 4.0 * inch],
    )
    tbl.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1),
         [cream, colors.HexColor("#f0ede8")]),
        ("GRID",          (0, 0), (-1, -1), 0.3, colors.HexColor("#d8cfb8")),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING",   (0, 0), (-1, -1), 5),
    ]))
    return tbl


def _audit_flowables(entry: dict, n: int, st: dict) -> list:
    return [
        Paragraph(
            f"Edit {n}  —  {(entry.get('edited_at') or '—')[:19]}"
            f"  by {entry.get('edited_by', '—')}",
            st["whc_section"],
        ),
        Paragraph(f"Reason: {entry.get('reason', '—')}", st["whc_body"]),
    ]
