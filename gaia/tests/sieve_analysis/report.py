"""
Sieve Analysis (ASTM D422) — PDF report generator.

Sections:
  01 · SESSION       — project, sample, technician, sieve set, material source
  02 · SIEVE TABLE   — opening, mass retained, cum. %, % passing
  03 · COEFFICIENTS  — D10, D30, D60, Cu, Cc
  04 · PSD CURVE     — grain-size distribution chart
  05 · NOTES
  APPENDIX           — audit trail (when edits exist)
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
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
    Spacer, Table, TableStyle,
)

from ...models import Project, Sample
from ... import storage as _root_storage
from ...ui.psd_chart import render_psd_png_bytes
from .protocol import ASTM_REF, MATERIAL_SOURCE_LABELS, TEST_CODE

# Imported lazily inside _append_psd_chart to avoid circular imports at module load
_HYD_STORAGE: Any = None
_LASER_STORAGE: Any = None


def _hydro_storage():
    global _HYD_STORAGE
    if _HYD_STORAGE is None:
        from ..hydrometer import storage as _s
        _HYD_STORAGE = _s
    return _HYD_STORAGE


def _laser_storage():
    global _LASER_STORAGE
    if _LASER_STORAGE is None:
        from ..laser_psa import storage as _s
        _LASER_STORAGE = _s
    return _LASER_STORAGE

REPORT_PREFIX = "sieve_analysis"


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
    cream  = "#faf8f5"
    ink    = "#2a2218"
    muted  = "#6a5f4e"
    bronze = "#7b6b4a"

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "eyebrow":    ps("eyebrow",    fontSize=8,  textColor=colors.HexColor(muted),
                         spaceAfter=6),
        "display":    ps("display",    fontSize=20, fontName="Helvetica-Bold",
                         textColor=colors.HexColor(ink), leading=26, spaceAfter=10),
        "lede":       ps("lede",       fontSize=10, textColor=colors.HexColor(muted),
                         leading=14, spaceAfter=14),
        "section":    ps("section",    fontSize=9,  fontName="Helvetica-Bold",
                         textColor=colors.HexColor(bronze),
                         spaceBefore=16, spaceAfter=6),
        "body":       ps("body",       fontSize=9,  textColor=colors.HexColor(ink),
                         spaceAfter=3),
        "body_muted": ps("body_muted", fontSize=9,  textColor=colors.HexColor(muted),
                         spaceAfter=3),
        "table_note": ps("table_note", fontSize=7,  textColor=colors.HexColor(muted),
                         spaceAfter=2),
        "warning":    ps("warning",    fontSize=8,
                         textColor=colors.HexColor("#8b3a3a"), spaceAfter=4),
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
        title=f"Sieve Analysis — {sample.label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{TEST_CODE} · {project.code} · {sample.label}",
    )

    story: list = []
    st = _styles()
    inputs  = record.get("inputs",  {})
    results = record.get("results", {})

    # Title block
    story.append(Paragraph(f"Project {project.code}", st["eyebrow"]))
    story.append(Paragraph(f"Sieve Analysis — {sample.label}", st["display"]))
    edit_count = len(record.get("edit_history") or [])
    story.append(Paragraph(
        f"<i>{project.name} · Soil type: {record.get('soil_type', '—')}"
        f" · {ASTM_REF}"
        + (f" · {edit_count} edit(s) on record" if edit_count else "")
        + "</i>",
        st["lede"],
    ))
    story.append(Spacer(1, 6))

    _append_session(story, st, project, sample, record, inputs)
    _append_sieve_table(story, st, results)
    _append_coefficients(story, st, results)
    _append_psd_chart(story, st, results, inputs, project, sample)

    notes = (inputs.get("notes") or "").strip()
    if notes:
        story.append(Paragraph("05 · NOTES", st["section"]))
        story.append(Paragraph(notes, st["body"]))

    history = record.get("edit_history") or []
    if history:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · AUDIT TRAIL", st["section"]))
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
    inputs: dict,
) -> None:
    story.append(Paragraph("01 · SESSION", st["section"]))
    src = inputs.get("material_source", "standalone")
    src_label = MATERIAL_SOURCE_LABELS.get(src, src)
    linked_id = inputs.get("linked_hydrometer_record_id") or "none"
    rows = [
        ("Project",          f"{project.code} — {project.name}"),
        ("Sample",           f"{sample.label}  ·  {record.get('soil_type', '—')}"),
        ("Technician",       record.get("technician", "—")),
        ("Saved",            (record.get("saved_at") or "—")[:19]),
        ("ASTM reference",   ASTM_REF),
        ("Material source",  src_label),
        ("Hydrometer link",  linked_id),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 6))


def _append_sieve_table(story: list, st: dict, results: dict) -> None:
    story.append(Paragraph("02 · SIEVE DATA", st["section"]))

    Md       = results.get("Md_g", 0) or 0
    pan      = results.get("pan_g", 0) or 0
    total    = results.get("total_recovered_g", 0) or 0
    recovery = results.get("recovery_pct", 0) or 0
    rows_data = results.get("rows") or []

    story.append(Paragraph(
        f"Dry mass: {Md:.2f} g   Pan: {pan:.2f} g   "
        f"Total recovered: {total:.2f} g   Recovery: {recovery:.1f}%",
        st["body"],
    ))
    if abs(recovery - 100) > 0.3:
        story.append(Paragraph(
            f"Warning: recovery is {recovery:.1f}% — acceptable range 99.7–100.3%.",
            st["warning"],
        ))
    story.append(Spacer(1, 4))

    header = [
        "Opening\n(mm)", "No.", "Retained\n(g)", "Cum. ret.\n(g)",
        "% Ret.", "Cum. %\nret.", "% Passing",
    ]
    tbl_data = [header]
    for r in rows_data:
        op = r["opening_mm"]
        tbl_data.append([
            f"{op:.1f}" if op >= 1.0 else f"{op:.3f}",
            _sieve_no_label(op),
            f"{r['mass_retained_g']:.2f}",
            f"{r['cum_retained_g']:.2f}",
            f"{r['pct_retained']:.1f}",
            f"{r['cum_pct_retained']:.1f}",
            f"{r['pct_passing']:.1f}",
        ])
    tbl_data.append(["Pan", "—", f"{pan:.2f}", f"{total:.2f}", "—", "—", "—"])

    col_w = [0.85*inch, 0.75*inch, 0.85*inch, 0.85*inch, 0.65*inch, 0.80*inch, 0.75*inch]
    tbl = Table(tbl_data, colWidths=col_w, repeatRows=1)
    bronze = colors.HexColor("#7b6b4a")
    cream  = colors.HexColor("#faf8f5")
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), bronze),
        ("TEXTCOLOR",     (0, 0), (-1, 0), cream),
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 8),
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


def _append_coefficients(story: list, st: dict, results: dict) -> None:
    story.append(Paragraph("03 · GRADATION COEFFICIENTS", st["section"]))

    def _f(v: Any) -> str:
        return str(v) if v is not None else "—  (outside data range)"

    rows = [
        ("D10 — effective size (mm)", _f(results.get("D10"))),
        ("D30 (mm)",                  _f(results.get("D30"))),
        ("D60 (mm)",                  _f(results.get("D60"))),
        ("Cu = D60 / D10",            _f(results.get("Cu"))),
        ("Cc = D30² / (D60 × D10)",   _f(results.get("Cc"))),
    ]
    story.append(_kv_table(rows))
    story.append(Spacer(1, 6))


def _append_psd_chart(
    story: list, st: dict,
    results: dict, inputs: dict,
    project: Any, sample: Any,
) -> None:
    rows_data = results.get("rows") or []
    if not rows_data:
        return

    sieve_Ds = [r["opening_mm"] for r in rows_data]
    sieve_Ns = [r["pct_passing"] for r in rows_data]

    # --- Hydrometer series (brown circles) ----------------------------
    hydro_Ds: list | None = None
    hydro_Ns: list | None = None
    hydro_note = ""

    combined_Ds: list | None = results.get("combined_Ds")
    combined_Ns: list | None = results.get("combined_Ns")
    if combined_Ds and combined_Ns and len(combined_Ds) > len(sieve_Ds):
        n = len(sieve_Ds)
        hydro_Ds = combined_Ds[n:]
        hydro_Ns = combined_Ns[n:]
        src = inputs.get("material_source", "standalone")
        scale_note = "" if src == "washed_hydrometer" else " (scaled, ASTM D422 §10.2)"
        hydro_note = f"hydrometer (linked at entry{scale_note})"
    else:
        try:
            hyd_rec = _hydro_storage().load_record(project, sample.label)
            if hyd_rec:
                readings = hyd_rec.get("results", {}).get("readings") or []
                pts = [
                    (r["Dm_mm"], r["Nm_pct"]) for r in readings
                    if r.get("Dm_mm") is not None and r.get("Nm_pct") is not None
                ]
                if pts:
                    hydro_Ds = [p[0] for p in pts]
                    hydro_Ns = [p[1] for p in pts]
                    hydro_note = "hydrometer (record on disk)"
        except Exception:
            pass

    # --- Laser PSA series (purple diamonds) — always try independently -
    laser_Ds: list | None = None
    laser_Ns: list | None = None
    try:
        laser_rec = _laser_storage().load_record(project, sample.label)
        if laser_rec:
            d_vals = (laser_rec.get("results") or {}).get("d_values") or {}
            _PCT = [3, 10, 16, 25, 30, 50, 60, 75, 84, 90, 97]
            pts = []
            for p in _PCT:
                v = d_vals.get(str(p)) or d_vals.get(p)
                if v is not None and float(v) > 0:
                    pts.append((float(v) / 1000.0, float(p)))
            if pts:
                pts.sort()
                laser_Ds = [t[0] for t in pts]
                laser_Ns = [t[1] for t in pts]
    except Exception:
        pass

    story.append(Paragraph("04 · GRAIN-SIZE DISTRIBUTION CURVE", st["section"]))
    story.append(Spacer(1, 4))

    png = render_psd_png_bytes(
        hydro_Ds=hydro_Ds,
        hydro_Ns=hydro_Ns,
        sieve_Ds=sieve_Ds,
        sieve_Ns=sieve_Ns,
        laser_Ds=laser_Ds,
        laser_Ns=laser_Ns,
        width_in=6.5,
        height_in=3.2,
    )
    story.append(Image(io.BytesIO(png), width=6.5 * inch, height=3.2 * inch))
    story.append(Spacer(1, 4))
    note_parts = ["Blue squares: sieve analysis (this test)."]
    if hydro_Ds:
        note_parts.append(f"  Brown circles: {hydro_note}.")
    if laser_Ds:
        note_parts.append("  Purple diamonds: laser PSA percentile d-values.")
    note_parts.append(
        "  X-axis: particle diameter (mm, log scale, coarser on left)."
        "  Y-axis: cumulative % finer by mass."
    )
    story.append(Paragraph("".join(note_parts), st["table_note"]))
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
            Paragraph(k, ParagraphStyle("k", fontName="Helvetica-Bold",
                                        fontSize=8, textColor=bronze)),
            Paragraph(v, ParagraphStyle("v", fontSize=8, textColor=ink)),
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
            st["section"],
        ),
        Paragraph(f"Reason: {entry.get('reason', '—')}", st["body"]),
    ]


_SIEVE_NO_MAP: list[tuple[float, str]] = [
    (75.0,  "3 in"),    (50.0,  "2 in"),    (37.5, "1.5 in"),
    (25.0,  "1 in"),    (19.0,  "3/4 in"),  (9.5,  "3/8 in"),
    (4.75,  "No. 4"),   (2.00,  "No. 10"),  (0.85, "No. 20"),
    (0.425, "No. 40"),  (0.25,  "No. 60"),  (0.106,"No. 140"),
    (0.075, "No. 200"),
]


def _sieve_no_label(opening_mm: float) -> str:
    for d, lbl in _SIEVE_NO_MAP:
        if abs(opening_mm - d) < d * 0.03:
            return lbl
    return ""


def _on_page(canvas, doc) -> None:
    canvas.saveState()
    w, h = LETTER
    canvas.setFillColor(colors.HexColor("#3a3028"))
    canvas.rect(0, h - 0.55 * inch, w, 0.55 * inch, fill=1, stroke=0)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.setFillColor(colors.HexColor("#faf8f5"))
    canvas.drawString(0.75 * inch, h - 0.34 * inch, "GAIA  ·  Sieve Analysis")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(w - 0.75 * inch, h - 0.34 * inch, ASTM_REF)
    canvas.setFillColor(colors.HexColor("#6a5f4e"))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {doc.page}")
    canvas.restoreState()
