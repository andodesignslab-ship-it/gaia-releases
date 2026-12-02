"""
Permeability — Constant Head (ASTM D2434) — PDF report generator.

Sections:
  01 · SESSION     — project, technician, date, sample, soil type
  02 · SPECIMEN    — diameter, total length, manometer distance (L),
                     tap-to-edge distances, computed area
  03 · TRIALS      — table: Trial | Q | h | t | T | μ ratio | k_T | k₂₀
  04 · RESULTS     — mean k_T, mean k₂₀, std dev
  05 · NOTES       — omitted when empty
  APPENDIX         — audit trail (omitted when no edits)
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
from ...timefmt import format_seconds_with_hms
from .protocol import ASTM_REF, TEST_CODE

TEST_NAME     = "Permeability — Constant Head"
REPORT_PREFIX = "perm_ch"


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
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "pch_eyebrow":    ps("pch_eyebrow",    fontSize=8,  textColor=colors.HexColor(muted),
                              spaceAfter=6),
        "pch_display":    ps("pch_display",    fontSize=20, fontName="Helvetica-Bold",
                              textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "pch_lede":       ps("pch_lede",       fontSize=10, textColor=colors.HexColor(muted),
                              leading=14, spaceAfter=14),
        "pch_section":    ps("pch_section",    fontSize=9,  fontName="Helvetica-Bold",
                              textColor=colors.HexColor(bronze),
                              spaceBefore=16, spaceAfter=6),
        "pch_body":       ps("pch_body",       fontSize=9,  textColor=colors.HexColor(ink),
                              spaceAfter=3),
        "pch_body_muted": ps("pch_body_muted", fontSize=9,  textColor=colors.HexColor(muted),
                              spaceAfter=3),
        "pch_table_note": ps("pch_table_note", fontSize=7,  textColor=colors.HexColor(muted),
                              spaceAfter=2),
    }


# ---------------------------------------------------------------------------
# Page template
# ---------------------------------------------------------------------------

def _on_page(canvas, doc) -> None:
    canvas.saveState()
    w, h = LETTER
    canvas.setFillColor(colors.HexColor("#3a3028"))
    canvas.rect(0, h - 0.55 * inch, w, 0.55 * inch, fill=1, stroke=0)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.setFillColor(colors.HexColor("#faf8f5"))
    canvas.drawString(0.75 * inch, h - 0.34 * inch, f"GAIA  ·  {TEST_NAME}")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(w - 0.75 * inch, h - 0.34 * inch, TEST_CODE)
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

    edit_count = len(record.get("edit_history") or [])
    story.append(Paragraph(f"Project {project.code}", st["pch_eyebrow"]))
    story.append(Paragraph(f"{TEST_NAME} — {sample.label}", st["pch_display"]))
    story.append(Paragraph(
        f"<i>{project.name} · {ASTM_REF} · {(record.get('saved_at') or '—')[:10]}"
        f" · {record.get('technician', '—')}"
        + (f" · {edit_count} edit(s) on record" if edit_count else "")
        + "</i>",
        st["pch_lede"],
    ))
    story.append(Spacer(1, 6))

    _append_session(story, st, project, sample, record)
    _append_specimen(story, st, inputs, results)
    _append_trials(story, st, results)
    _append_results(story, st, results)

    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("05 · NOTES", st["pch_section"]))
        story.append(Paragraph(notes, st["pch_body"]))

    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · AUDIT TRAIL", st["pch_section"]))
        for i, entry in enumerate(history, 1):
            story.append(KeepTogether(_audit_flowables(entry, i, st)))
            story.append(Spacer(1, 10))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _append_session(
    story: list, st: dict, project: Project, sample: Sample, record: dict
) -> None:
    story.append(Paragraph("01 · SESSION", st["pch_section"]))
    rows = [
        ("Project",    f"{project.code} — {project.name}"),
        ("Technician", record.get("technician", "—")),
        ("Date",       (record.get("saved_at") or "—")[:19]),
        ("Sample",     sample.label),
        ("Soil type",  record.get("soil_type", "—")),
        ("Method",     ASTM_REF),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 6))


def _append_specimen(story: list, st: dict, inputs: dict, results: dict) -> None:
    story.append(Paragraph("02 · SPECIMEN", st["pch_section"]))
    spec = inputs.get("specimen", {})

    def _cm(key: str) -> str:
        v = spec.get(key)
        return f"{v} cm" if v is not None else "—"

    rows = [
        ("Diameter (d)",                     _cm("diameter_cm")),
        ("Total specimen length",            _cm("total_length_cm")),
        ("Manometer distance (L)",           _cm("manometer_dist_cm")),
        ("Top tap to top edge",              _cm("manometer_top_cm")),
        ("Bottom tap to bottom edge",        _cm("manometer_bot_cm")),
        ("Cross-sectional area (pi*d²/4)",   f"{results.get('area_cm2', '—')} cm²"),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 6))


def _append_trials(story: list, st: dict, results: dict) -> None:
    story.append(Paragraph("03 · TRIALS", st["pch_section"]))

    trials = results.get("trials") or []
    if not trials:
        story.append(Paragraph("No trial data found.", st["pch_body_muted"]))
        story.append(Spacer(1, 6))
        return

    header = ["#", "Q (cm³)", "h (cm)", "t (s)", "T (°C)", "mu_T/mu_20", "k_T (cm/s)", "k_20 (cm/s)"]
    tbl_data = [header]
    for tr in trials:
        tbl_data.append([
            str(tr.get("trial_id",      "—")),
            f"{tr.get('volume_cm3', 0):.2f}",
            f"{tr.get('head_cm',    0):.2f}",
            format_seconds_with_hms(tr.get('time_s', 0), sep="\n"),
            f"{tr.get('temperature_c', 0):.1f}",
            f"{tr.get('visc_ratio',    0):.4f}",
            f"{tr.get('k_t',           0):.2e}",
            f"{tr.get('k_20',          0):.2e}",
        ])

    bronze = colors.HexColor("#7b6b4a")
    cream  = colors.HexColor("#faf8f5")

    col_w = [
        0.35 * inch,  # #
        0.80 * inch,  # Q
        0.72 * inch,  # h
        0.72 * inch,  # t
        0.65 * inch,  # T
        0.78 * inch,  # μ ratio
        0.94 * inch,  # k_T
        0.94 * inch,  # k₂₀
    ]
    tbl = Table(tbl_data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), bronze),
        ("TEXTCOLOR",      (0, 0), (-1, 0), cream),
        ("FONTNAME",       (0, 0), (-1, 0), "Courier-Bold"),
        ("FONTSIZE",       (0, 0), (-1, 0), 7),
        ("FONTNAME",       (0, 1), (-1, -1), "Courier"),
        ("FONTSIZE",       (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.HexColor("#faf8f5"), colors.HexColor("#f0ede8")]),
        ("GRID",           (0, 0), (-1, -1), 0.4, colors.HexColor("#c9c0a6")),
        ("ALIGN",          (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING",     (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 3),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "L (manometer distance) used in Darcy's law: k = Q·L / (A·h·t). "
        "Viscosity correction (mu_T/mu_20) applied per trial.",
        st["pch_table_note"],
    ))
    story.append(Spacer(1, 6))


def _append_results(story: list, st: dict, results: dict) -> None:
    story.append(Paragraph("04 · RESULTS", st["pch_section"]))

    def _fmt_k(v: Any) -> str:
        if v is None:
            return "—"
        try:
            return f"{float(v):.2e} cm/s"
        except (TypeError, ValueError):
            return str(v)

    rows = [
        ("Mean k_T (cm/s)",  _fmt_k(results.get("mean_k_t"))),
        ("Std dev k_T",      _fmt_k(results.get("std_k_t"))
                             if results.get("std_k_t") is not None
                             else "— (single trial)"),
        ("Mean k_20 (cm/s)", _fmt_k(results.get("mean_k_20"))),
        ("Std dev k_20",     _fmt_k(results.get("std_k_20"))
                             if results.get("std_k_20") is not None
                             else "— (single trial)"),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 4))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _kv_table(rows: list[tuple[str, str]]) -> Table:
    bronze = colors.HexColor("#7b6b4a")
    cream  = colors.HexColor("#faf8f5")
    ink    = colors.HexColor("#2a2218")
    tbl = Table(
        [[
            Paragraph(k, ParagraphStyle("pch_k", fontName="Helvetica-Bold",
                                        fontSize=8, textColor=bronze)),
            Paragraph(v, ParagraphStyle("pch_v", fontSize=8, textColor=ink)),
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
            st["pch_section"],
        ),
        Paragraph(f"Reason: {entry.get('reason', '—')}", st["pch_body"]),
    ]
