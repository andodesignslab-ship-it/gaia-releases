"""
Kozeny–Carman hydraulic conductivity — PDF report (derived calculation).

Two variants, both recomputed from upstream records at export time:

  PSD-only            reports/kc_psd__<sample>.pdf
    01 · SOURCES   — where D10, ρd and Gs came from
    02 · INPUTS    — D10, ρd, Gs, n, e
    03 · RESULT    — k20
    04 · METHOD    — equations and constants
    Notes          — warnings / pending upstream data

  Organic-corrected   reports/kc_om__<sample>.pdf
    01 · SOURCES
    02 · ORGANIC INPUTS — LOI, f_OM, measured/estimated ρd and WHC
    03 · ROUTES         — every (ρd × n) route with k20; adopted route marked
    04 · RESULT         — adopted k20
    05 · METHOD         — equations, fit parameters, R², calibration range
    APPENDIX · REFERENCE GRAPHS — attached graph images (when present)
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
    Table, TableStyle,
)

from ...models import Project, Sample
from ... import storage as _root_storage
from . import reference as kc_reference
from .calc import KCOrganicResult, KCResult
from .protocol import (
    D10_SOURCE_LABELS, EQUATIONS, GS_MEASURED, TEST_CODE_OM, TEST_CODE_PSD,
    TEST_NAME_OM, TEST_NAME_PSD,
)

BRONZE = colors.HexColor("#7b6b4a")
CREAM  = colors.HexColor("#faf8f5")
INK    = colors.HexColor("#2a2218")
MUTED  = colors.HexColor("#6a5f4e")


def report_path(project: Project, sample_label: str, variant: str) -> Path:
    return (_root_storage.project_path(project) / "reports"
            / f"kc_{variant}__{sample_label}.pdf")


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _f(v: Any, fmt: str, unit: str = "") -> str:
    if v is None:
        return "—"
    return f"{format(float(v), fmt)}{(' ' + unit) if unit else ''}"


def _k(v: Any) -> str:
    return "—" if v is None else f"{float(v):.2e} cm/s"


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "eyebrow": ps("kc_eyebrow", fontSize=8, textColor=MUTED, spaceAfter=6),
        "display": ps("kc_display", fontSize=18, fontName="Helvetica-Bold",
                      textColor=INK, leading=24, spaceAfter=10),
        "lede":    ps("kc_lede", fontSize=10, textColor=MUTED, leading=14, spaceAfter=14),
        "section": ps("kc_section", fontSize=9, fontName="Helvetica-Bold",
                      textColor=BRONZE, spaceBefore=16, spaceAfter=6),
        "body":    ps("kc_body", fontSize=9, textColor=INK, spaceAfter=3, leading=12),
        "mono":    ps("kc_mono", fontSize=8, textColor=INK, spaceAfter=3, leading=11),
        "note":    ps("kc_note", fontSize=7, textColor=MUTED, spaceAfter=2),
        "pending": ps("kc_pending", fontSize=9, textColor=colors.HexColor("#a24518"),
                      spaceAfter=3),
    }


def _kv_table(rows: list[tuple[str, str]]) -> Table:
    tbl = Table(
        [[Paragraph(k, ParagraphStyle("kc_k", fontName="Helvetica-Bold",
                                      fontSize=8, textColor=BRONZE)),
          Paragraph(v, ParagraphStyle("kc_v", fontSize=8, textColor=INK))]
         for k, v in rows],
        colWidths=[2.5 * inch, 4.0 * inch],
    )
    tbl.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [CREAM, colors.HexColor("#f0ede8")]),
        ("GRID",           (0, 0), (-1, -1), 0.3, colors.HexColor("#d8cfb8")),
        ("TOPPADDING",     (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 3),
        ("LEFTPADDING",    (0, 0), (-1, -1), 5),
    ]))
    return tbl


def _page_cb(test_name: str, code: str):
    def _on_page(canvas, doc) -> None:
        canvas.saveState()
        w, h = LETTER
        canvas.setFillColor(colors.HexColor("#3a3028"))
        canvas.rect(0, h - 0.55 * inch, w, 0.55 * inch, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(CREAM)
        canvas.drawString(0.75 * inch, h - 0.34 * inch, f"GAIA  ·  {test_name}")
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 0.75 * inch, h - 0.34 * inch, code)
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 7)
        canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {doc.page}")
        canvas.restoreState()
    return _on_page


def _doc(out: Path, title: str, project: Project, code: str, label: str) -> SimpleDocTemplate:
    out.parent.mkdir(parents=True, exist_ok=True)
    return SimpleDocTemplate(
        str(out), pagesize=LETTER,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=1.0 * inch, bottomMargin=0.7 * inch,
        title=f"{title} — {label}",
        author=project.person_in_charge or "GAIA",
        subject=f"{code} · {project.code} · {label}",
    )


def _header(story: list, st: dict, project: Project, sample: Sample, name: str) -> None:
    story.append(Paragraph(f"Project {project.code}", st["eyebrow"]))
    story.append(Paragraph(f"{name} — {sample.label}", st["display"]))
    story.append(Paragraph(
        f"<i>{project.name} · Derived estimate — recalculated from upstream test "
        f"records on {datetime.now().isoformat(timespec='seconds').replace('T', ' ')}</i>",
        st["lede"],
    ))


def _source_rows(d10_source: str | None, gs_source: str, extra: list[tuple[str, str]]
                 ) -> list[tuple[str, str]]:
    return [
        ("D10 source", D10_SOURCE_LABELS.get(d10_source or "", "Pending — no PSD test with D10")),
        ("Gs source", "Measured (Specific Gravity test)" if gs_source == GS_MEASURED
         else "Assumed (user-entered)"),
        *extra,
    ]


def _warnings(story: list, st: dict, warnings: list[str]) -> None:
    if not warnings:
        return
    story.append(Paragraph("NOTES · PENDING / WARNINGS", st["section"]))
    for w in warnings:
        story.append(Paragraph(f"• {w}", st["pending"]))


# ---------------------------------------------------------------------------
# PSD-only
# ---------------------------------------------------------------------------

def generate_psd_report(project: Project, sample: Sample, r: KCResult) -> Path:
    out = report_path(project, sample.label, "psd")
    doc = _doc(out, TEST_NAME_PSD, project, TEST_CODE_PSD, sample.label)
    st = _styles()
    story: list = []
    _header(story, st, project, sample, TEST_NAME_PSD)

    story.append(Paragraph("01 · SOURCES", st["section"]))
    story.append(_kv_table(_source_rows(r.d10_source, r.gs_source, [
        ("Dry density source", (r.rho_d_source or "Density test (ASTM D7263)")
         if r.rho_d is not None else "Pending — Density / MC volume not yet recorded"),
        ("Porosity source", "Measured — Density test, 100 % saturated wet specimen"
         if r.n_source == "measured" else "Computed from ρd and Gs"
         if r.porosity is not None else "—"),
    ])))

    story.append(Paragraph("02 · INPUTS", st["section"]))
    story.append(_kv_table([
        ("D10", _f(r.d10_mm, ".4f", "mm")),
        ("Dry density ρd", _f(r.rho_d, ".3f", "g/cm³")),
        ("Specific gravity Gs", _f(r.gs, ".3f")),
        ("Porosity n", _f(r.porosity, ".4f")),
        ("Void ratio e", _f(r.void_ratio, ".4f")),
    ]))

    story.append(Paragraph("03 · RESULT", st["section"]))
    story.append(_kv_table([("k20 (Kozeny–Carman)", _k(r.k20_cm_s))]))

    story.append(Paragraph("04 · METHOD", st["section"]))
    for key in (("kc", "n_sat", "e") if r.n_source == "measured" else ("kc", "n_gs", "e")):
        story.append(Paragraph(EQUATIONS[key], st["mono"]))
    story.append(Paragraph(
        "Estimate from grain size and porosity only; assumes saturated, "
        "non-plastic granular media. Indicative, not a substitute for measured k.",
        st["note"]))

    _warnings(story, st, r.warnings)
    cb = _page_cb(TEST_NAME_PSD, TEST_CODE_PSD)
    doc.build(story, onFirstPage=cb, onLaterPages=cb)
    return out


# ---------------------------------------------------------------------------
# Organic-corrected
# ---------------------------------------------------------------------------

def generate_om_report(
    project: Project, sample: Sample, r: KCOrganicResult, ref: dict[str, Any],
) -> Path:
    out = report_path(project, sample.label, "om")
    doc = _doc(out, TEST_NAME_OM, project, TEST_CODE_OM, sample.label)
    st = _styles()
    story: list = []
    _header(story, st, project, sample, TEST_NAME_OM)

    story.append(Paragraph("01 · SOURCES", st["section"]))
    story.append(_kv_table(_source_rows(r.d10_source, r.gs_source, [
        ("LOI source", "LOI test (ASTM D2974)" if r.loi_pct is not None
         else "Pending — LOI not yet recorded"),
        ("Measured ρd", "Density test" if r.rho_d_measured is not None else "Not recorded"),
        ("Measured WHC", "WHC test" if r.whc_measured_pct is not None else "Not recorded"),
        ("Reference relations",
         ("GAIA defaults (supplied fits)" if ref.get("is_default")
          else f"Updated {str(ref.get('updated_at') or '—')[:19]} by {ref.get('updated_by') or '—'}")),
    ])))

    story.append(Paragraph("02 · ORGANIC INPUTS", st["section"]))
    story.append(_kv_table([
        ("D10", _f(r.d10_mm, ".4f", "mm")),
        ("LOI (= SOM)", _f(r.loi_pct, ".2f", "%")),
        ("f_OM = LOI/100", _f(r.f_om, ".4f")),
        ("Gs", _f(r.gs, ".3f")),
        ("ρd measured", _f(r.rho_d_measured, ".3f", "g/cm³")),
        ("ρd estimated from LOI (Adams)", _f(r.rho_d_estimated, ".3f", "g/cm³")),
        ("WHC measured", _f(r.whc_measured_pct, ".1f", "%")),
        ("WHC estimated from LOI", _f(r.whc_estimated_pct, ".1f", "%")),
    ]))

    story.append(Paragraph("03 · ROUTES", st["section"]))
    cell = ParagraphStyle("kc_rt", fontSize=7, textColor=INK, leading=9)
    rows = [["", "Route", "ρd (g/cm³)", "WHC (%)", "n", "e", "k20 (cm/s)"]]
    for rt in r.routes:
        whc_txt = "—"
        if rt.whc_pct is not None:
            whc_txt = _f(rt.whc_pct, ".1f") + (f" ({rt.whc_source})" if rt.whc_source else "")
        note = f"<br/><font size=6 color='#a24518'>{rt.note}</font>" if rt.note else ""
        rows.append([
            ">" if rt.key == r.adopted_key else "",
            Paragraph(rt.label + note, cell),
            _f(rt.rho_d, ".3f"),
            whc_txt,
            _f(rt.porosity, ".4f"),
            _f(rt.void_ratio, ".3f"),
            "—" if rt.k20_cm_s is None else f"{rt.k20_cm_s:.2e}",
        ])
    tbl = Table(rows, colWidths=[0.25 * inch, 2.15 * inch, 0.8 * inch, 1.1 * inch,
                                 0.6 * inch, 0.55 * inch, 0.85 * inch], repeatRows=1)
    style = [
        ("BACKGROUND",     (0, 0), (-1, 0), BRONZE),
        ("TEXTCOLOR",      (0, 0), (-1, 0), CREAM),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1, -1), 7),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [CREAM, colors.HexColor("#f0ede8")]),
        ("GRID",           (0, 0), (-1, -1), 0.4, colors.HexColor("#c9c0a6")),
        ("ALIGN",          (2, 0), (-1, -1), "CENTER"),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
    ]
    for i, rt in enumerate(r.routes, 1):
        if rt.key == r.adopted_key:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#dfe8d8")))
            style.append(("FONTNAME", (0, i), (-1, i), "Helvetica-Bold"))
    tbl.setStyle(TableStyle(style))
    story.append(tbl)
    story.append(Paragraph(
        "> = adopted route. Default: measured data first (measured n, then measured ρd + Gs), "
        "then LOI-based estimates.", st["note"]))

    story.append(Paragraph("04 · RESULT", st["section"]))
    ad = r.adopted
    story.append(_kv_table([
        ("Adopted route", ad.label if ad else "—"),
        ("k20 (Kozeny–Carman, organic-corrected)", _k(ad.k20_cm_s if ad else None)),
    ]))

    story.append(Paragraph("05 · METHOD", st["section"]))
    for key in ("kc", "n_sat", "n_gs", "n_whc", "e", "adams", "whc_som"):
        story.append(Paragraph(EQUATIONS[key], st["mono"]))
    rr, wr = ref["rho_d_relation"], ref["whc_relation"]
    story.append(Spacer(1, 4))
    story.append(_kv_table([
        ("ρd–OM fit (Adams 1973)",
         f"ρ_OM = {rr['rho_om']} g/cm³, ρ_min = {rr['rho_min']} g/cm³, "
         f"R² = {rr.get('r2', '—')}, n = {rr.get('n_points', '—')}, "
         f"LOI range {rr.get('loi_min', '—')}–{rr.get('loi_max', '—')} %"),
        ("SOM–WHC fit (saturating)",
         f"a = {wr['a']}, b = {wr['b']}, R² = {wr.get('r2', '—')}, "
         f"n = {wr.get('n_points', '—')}, LOI range {wr.get('loi_min', '—')}–{wr.get('loi_max', '—')} %"),
        ("ρd–OM source", rr.get("source") or "—"),
        ("SOM–WHC source", wr.get("source") or "—"),
    ]))
    story.append(Paragraph(
        "Organic content is taken as LOI (%) directly (SOM = LOI). LOI also "
        "includes carbonate and structural-water loss; interpret carbonate-rich "
        "samples with care.", st["note"]))

    _warnings(story, st, r.warnings)

    graphs = [(rel.get("title", ""), kc_reference.graph_path(rel.get("graph_file")))
              for rel in (rr, wr)]
    graphs = [(t, p) for t, p in graphs if p is not None]
    if graphs:
        story.append(PageBreak())
        story.append(Paragraph("APPENDIX · REFERENCE GRAPHS", st["section"]))
        for title, p in graphs:
            try:
                img = Image(str(p))
                scale = min(6.5 * inch / img.imageWidth, 4.2 * inch / img.imageHeight)
                img.drawWidth = img.imageWidth * scale
                img.drawHeight = img.imageHeight * scale
                story.append(KeepTogether([Paragraph(title, st["body"]), img, Spacer(1, 10)]))
            except Exception as e:  # noqa: BLE001 — unreadable image must not kill the report
                story.append(Paragraph(f"{title}: could not embed graph ({e}).", st["pending"]))

    cb = _page_cb(TEST_NAME_OM, TEST_CODE_OM)
    doc.build(story, onFirstPage=cb, onLaterPages=cb)
    return out
