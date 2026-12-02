"""
Project-level comprehensive PDF report.

Sections:
  1. Cover page — project metadata, sample list, generation date
  2. Test coverage matrix — samples x tests ("Y" or blank)
  3. Per-test sections — equations, summary table, chart
     Moisture Content, Density, Specific Gravity, pH, WHC, LOI,
     Laser PSA, Sieve Analysis, Perm CH, Perm FH
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, PageBreak, Paragraph,
    SimpleDocTemplate, Spacer, Table, TableStyle,
)

from ..models import Project, Sample
from .. import storage as _root_storage
from ..tests.moisture_content import storage as mc_st
from ..tests.density import storage as density_st
from ..tests.specific_gravity import storage as sg_st
from ..tests.ph import storage as ph_st
from ..tests.whc import storage as whc_st
from ..tests.loi import storage as loi_st
from ..tests.laser_psa import storage as laser_st
from ..tests.sieve_analysis import storage as sieve_st
from ..tests.permeability_ch import storage as perm_ch_st
from ..tests.permeability_fh import storage as perm_fh_st

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _MPL = True
except ImportError:
    _MPL = False

# ---------------------------------------------------------------------------
# Palette (WinAnsi-safe labels throughout this file)
# ---------------------------------------------------------------------------
INK    = "#2a2218"
MUTED  = "#6a5f4e"
BRONZE = "#7b6b4a"
CREAM  = "#faf8f5"
LIGHT  = "#f0ede8"
RULE   = "#d8cfb8"

CHART_W = 6.0 * inch
CHART_H = 2.4 * inch
GRAIN_W = 6.0 * inch
GRAIN_H = 3.0 * inch


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def report_path(project: Project) -> Path:
    return _root_storage.project_path(project) / "reports" / "project_report.pdf"


def generate_report(project: Project) -> Path:
    out = report_path(project)
    out.parent.mkdir(parents=True, exist_ok=True)

    samples = sorted(project.samples, key=lambda s: s.label)
    st = _styles()

    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=1.0 * inch,
        bottomMargin=0.7 * inch,
        title=f"Project Report — {project.code}",
        author=project.person_in_charge or "GAIA",
        subject=f"Comprehensive Laboratory Report · {project.code}",
    )

    story: list = []
    _build_cover(story, st, project, samples)
    story.append(PageBreak())
    _build_matrix(story, st, project, samples)

    _build_moisture_section(story, st, project, samples)
    _build_density_section(story, st, project, samples)
    _build_sg_section(story, st, project, samples)
    _build_ph_section(story, st, project, samples)
    _build_whc_section(story, st, project, samples)
    _build_loi_section(story, st, project, samples)
    _build_laser_section(story, st, project, samples)
    _build_sieve_section(story, st, project, samples)
    _build_perm_ch_section(story, st, project, samples)
    _build_perm_fh_section(story, st, project, samples)

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return out


# ---------------------------------------------------------------------------
# Page header/footer
# ---------------------------------------------------------------------------

def _on_page(canvas, doc) -> None:
    canvas.saveState()
    w, h = LETTER
    canvas.setFillColor(colors.HexColor("#3a3028"))
    canvas.rect(0, h - 0.55 * inch, w, 0.55 * inch, fill=1, stroke=0)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.setFillColor(colors.HexColor(CREAM))
    canvas.drawString(0.75 * inch, h - 0.34 * inch, "GAIA  ·  Project Report")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(w - 0.75 * inch, h - 0.34 * inch, "COMPREHENSIVE")
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(w / 2, 0.4 * inch, f"Page {doc.page}")
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()

    def ps(name: str, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=base["Normal"], **kw)

    return {
        "display":  ps("rp_display", fontSize=22, fontName="Helvetica-Bold",
                        textColor=colors.HexColor(INK), leading=28, spaceAfter=8),
        "sub":      ps("rp_sub",     fontSize=11, textColor=colors.HexColor(MUTED),
                        leading=16, spaceAfter=10),
        "section":  ps("rp_section", fontSize=11, fontName="Helvetica-Bold",
                        textColor=colors.HexColor(BRONZE), spaceBefore=18, spaceAfter=6),
        "body":     ps("rp_body",    fontSize=9, textColor=colors.HexColor(INK),
                        spaceAfter=3),
        "eq":       ps("rp_eq",      fontSize=9, fontName="Courier",
                        textColor=colors.HexColor(INK), spaceAfter=4,
                        leftIndent=16, leading=14),
        "note":     ps("rp_note",    fontSize=7, textColor=colors.HexColor(MUTED),
                        spaceAfter=2),
    }


# ---------------------------------------------------------------------------
# 1. Cover page
# ---------------------------------------------------------------------------

def _build_cover(story: list, st: dict, project: Project,
                 samples: list[Sample]) -> None:
    story.append(Spacer(1, 0.6 * inch))
    story.append(Paragraph("Laboratory Geotechnical Report", st["sub"]))
    story.append(Paragraph(project.name or project.code, st["display"]))
    story.append(Spacer(1, 12))

    meta = [
        ("Project code",  project.code or "—"),
        ("Project name",  project.name or "—"),
        ("Location",      project.location or "—"),
        ("Responsible",   project.person_in_charge or "—"),
        ("Report date",   str(date.today())),
        ("Samples",       str(len(samples))),
    ]
    story.append(_kv_table(meta))
    story.append(Spacer(1, 18))

    if samples:
        story.append(Paragraph("Sample list", st["section"]))
        rows = [["#", "Sample ID"]]
        for i, s in enumerate(samples, 1):
            rows.append([str(i), s.label])
        tbl = Table(rows, colWidths=[0.5 * inch, 5.5 * inch])
        tbl.setStyle(_plain_style())
        story.append(tbl)


# ---------------------------------------------------------------------------
# 2. Test coverage matrix
# ---------------------------------------------------------------------------

_TEST_COLS = [
    ("MC",    mc_st),
    ("Den",   density_st),
    ("SG",    sg_st),
    ("pH",    ph_st),
    ("WHC",   whc_st),
    ("LOI",   loi_st),
    ("PSA",   laser_st),
    ("Sieve", sieve_st),
    ("k_CH",  perm_ch_st),
    ("k_FH",  perm_fh_st),
]


def _build_matrix(story: list, st: dict, project: Project,
                  samples: list[Sample]) -> None:
    story.append(Paragraph("Test Coverage Matrix", st["section"]))
    story.append(Paragraph("Y = data on record.  — = not yet performed.", st["note"]))
    story.append(Spacer(1, 4))

    header = ["Sample"] + [code for code, _ in _TEST_COLS]
    rows: list[list[str]] = [header]
    for s in samples:
        row: list[str] = [s.label]
        for _, mod in _TEST_COLS:
            rec = mod.load_record(project, s.label)
            row.append("Y" if rec else "—")
        rows.append(row)

    col_w = [1.4 * inch] + [0.55 * inch] * len(_TEST_COLS)
    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor(BRONZE)),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.HexColor(CREAM)),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1,  0), 7),
        ("FONTNAME",       (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE",       (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.HexColor(CREAM), colors.HexColor(LIGHT)]),
        ("GRID",           (0, 0), (-1, -1), 0.4, colors.HexColor(RULE)),
        ("ALIGN",          (1, 0), (-1, -1), "CENTER"),
        ("ALIGN",          (0, 0), (0,  -1), "LEFT"),
        ("TOPPADDING",     (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 3),
        ("LEFTPADDING",    (0, 0), (0,  -1), 5),
    ]))
    story.append(tbl)


# ---------------------------------------------------------------------------
# 3. Per-test section header helper
# ---------------------------------------------------------------------------

def _begin_test_section(story: list, st: dict, title: str, astm: str,
                         equations: list[str], note: str = "") -> None:
    story.append(PageBreak())
    story.append(Paragraph(f"{title}  —  {astm}", st["section"]))
    story.append(Paragraph("Governing equations:", st["body"]))
    for eq in equations:
        story.append(Paragraph(eq, st["eq"]))
    if note:
        story.append(Paragraph(note, st["note"]))
    story.append(Spacer(1, 6))


# ---------------------------------------------------------------------------
# 4. Individual test sections
# ---------------------------------------------------------------------------

def _build_moisture_section(story, st, project, samples):
    data = _load_results(mc_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Moisture Content", "ASTM D2216", [
        "w (%) = [(m_wet - m_dry) / m_dry] x 100",
        "rho_d (g/cm3) = rho_wet / (1 + w/100)",
        "theta_v (%) = w x rho_d / rho_w x 100    [rho_w = 1 g/cm3]",
    ])
    rows = [["Sample", "w (%)", "rho_d (g/cm3)", "theta_v (%)"]]
    labels, w_vals = [], []
    for label, r in data.items():
        rows.append([label,
                     _f(r.get("gravimetric_water_content_pct"), 2),
                     _f(r.get("dry_bulk_density_g_cm3"), 4),
                     _f(r.get("volumetric_water_content_pct"), 2)])
        labels.append(label)
        w_vals.append(r.get("gravimetric_water_content_pct"))
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, w_vals, "w (%)", "Gravimetric Water Content"))


def _build_density_section(story, st, project, samples):
    data = _load_results(density_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Bulk Density", "ASTM D7263 / D4253 / D4254", [
        "rho_wet (g/cm3) = m_total / V_total",
        "rho_d   (g/cm3) = m_dry   / V_total",
        "rho_d_max — minimum void ratio (ASTM D4253)",
        "rho_d_min — maximum void ratio (ASTM D4254)",
    ])
    rows = [["Sample", "rho_wet", "rho_d", "rho_d_max", "rho_d_min"]]
    labels, rd_vals = [], []
    for label, r in data.items():
        rows.append([label,
                     _f(r.get("wet_bulk_density_g_cm3"), 4),
                     _f(r.get("dry_bulk_density_g_cm3"), 4),
                     _f(r.get("max_dry_bulk_density_g_cm3"), 4),
                     _f(r.get("min_dry_bulk_density_g_cm3"), 4)])
        labels.append(label)
        rd_vals.append(r.get("dry_bulk_density_g_cm3"))
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, rd_vals, "rho_d (g/cm3)", "Dry Bulk Density"))


def _build_sg_section(story, st, project, samples):
    data = _load_results(sg_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Specific Gravity", "ASTM D854", [
        "Gs = m_s / (m_s + m_fw - m_fws)  x  (rho_w_T / rho_w_20)",
        "Temperature correction per ASTM D854 Table 1",
    ])
    rows = [["Sample", "Gs (at 20 °C)"]]
    labels, gs_vals = [], []
    for label, r in data.items():
        gs = r.get("gs_at_20c_reported")
        rows.append([label, _f(gs, 4)])
        labels.append(label)
        gs_vals.append(gs)
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, gs_vals, "Gs", "Specific Gravity at 20 °C"))


def _build_ph_section(story, st, project, samples):
    data = _load_results(ph_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Soil pH", "ASTM D4972", [
        "pH_water = mean of replicates (1:1 soil:water, 30 min equilibration)",
        "pH_CaCl2 = mean of replicates (0.01 M CaCl2 suspension)",
    ])
    rows = [["Sample", "pH (water)", "pH (CaCl2)"]]
    labels, ph_vals = [], []
    for label, r in data.items():
        rows.append([label, _f(r.get("ph_water_avg"), 2), _f(r.get("ph_cacl2_avg"), 2)])
        labels.append(label)
        ph_vals.append(r.get("ph_water_avg"))
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, ph_vals, "pH", "Soil pH (water)"))


def _build_whc_section(story, st, project, samples):
    data = _load_results(whc_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Water Holding Capacity", "Haines (1930)", [
        "WHC (%)    = [(m_wet - m_dry) / m_dry] x 100  at saturation",
        "WHC_60 (%) = WHC at -60 cm matric potential (field capacity proxy)",
    ])
    rows = [["Sample", "WHC (%)", "WHC_60 (%)"]]
    labels, whc_vals = [], []
    for label, r in data.items():
        rows.append([label, _f(r.get("mean_whc_pct"), 2), _f(r.get("whc_60_pct"), 2)])
        labels.append(label)
        whc_vals.append(r.get("mean_whc_pct"))
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, whc_vals, "WHC (%)", "Water Holding Capacity"))


def _build_loi_section(story, st, project, samples):
    data = _load_results(loi_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Loss on Ignition", "ASTM D7348", [
        "LOI (%) = [(m_before - m_after) / m_before] x 100",
        "Ignition at 550 °C for 4 h (organic matter proxy)",
    ])
    rows = [["Sample", "LOI (%)"]]
    labels, loi_vals = [], []
    for label, r in data.items():
        lv = r.get("mean_loi_pct")
        rows.append([label, _f(lv, 2)])
        labels.append(label)
        loi_vals.append(lv)
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, loi_vals, "LOI (%)", "Loss on Ignition"))


def _build_laser_section(story, st, project, samples):
    records = {s.label: (laser_st.load_record(project, s.label) or {})
               for s in samples}
    records = {k: v for k, v in records.items() if v.get("results")}
    if not records:
        return
    _begin_test_section(story, st, "Laser Particle Size Analysis", "ISO 13320", [
        "Cu = D60 / D10",
        "Cc = D30^2 / (D60 x D10)",
        "k_Hazen (m/s)     = 116 x (D10_cm)^2   [Hazen, 1892]",
        "k_Terzaghi (cm/s) = 800 x [n^3/(1-n)^2] x (D10_cm)^2",
    ], note="Diameters in um. Clay < 2 um; Silt 2-63 um; Sand > 63 um.")

    rows = [["Sample", "D10 (um)", "D50 (um)", "D90 (um)",
             "Cu", "Cc", "Clay%", "Silt%", "Sand%"]]
    for label, rec in records.items():
        r  = rec.get("results", {})
        dv = r.get("d_values") or {}
        rows.append([label,
                     _dval(dv, 10), _dval(dv, 50), _dval(dv, 90),
                     _f(r.get("cu"), 3), _f(r.get("cc"), 3),
                     _f(r.get("pct_clay"), 2), _f(r.get("pct_silt"), 2),
                     _f(r.get("pct_sand"), 2)])
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))

    curves: list[tuple[str, list, list]] = []
    for label, rec in records.items():
        cumul = rec.get("results", {}).get("cumulative") or []
        if cumul:
            xs = [pt[0] / 1000.0 for pt in cumul]  # um -> mm
            ys = [pt[1] for pt in cumul]
            curves.append((label, xs, ys))
    _add_chart(story, _grain_size_chart(
        curves, "Laser PSA — Grain Size Distribution", "Diameter (mm)"))


def _build_sieve_section(story, st, project, samples):
    records = {s.label: (sieve_st.load_record(project, s.label) or {})
               for s in samples}
    records = {k: v for k, v in records.items() if v.get("results")}
    if not records:
        return
    _begin_test_section(story, st, "Sieve Analysis", "ASTM D6913 / D422", [
        "% passing = (mass finer / total dry mass) x 100",
        "Cu = D60 / D10",
        "Cc = D30^2 / (D60 x D10)",
    ])

    rows = [["Sample", "D10 (mm)", "D30 (mm)", "D60 (mm)", "Cu", "Cc", "Recovery%"]]
    for label, rec in records.items():
        r = rec.get("results", {})
        rows.append([label,
                     _f(r.get("D10"), 4), _f(r.get("D30"), 4), _f(r.get("D60"), 4),
                     _f(r.get("Cu"), 3), _f(r.get("Cc"), 3),
                     _f(r.get("recovery_pct"), 1)])
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))

    curves: list[tuple[str, list, list]] = []
    for label, rec in records.items():
        r = rec.get("results", {})
        ds = r.get("combined_Ds") or [row["opening_mm"] for row in r.get("rows", [])]
        ns = r.get("combined_Ns") or [row["pct_passing"] for row in r.get("rows", [])]
        if ds and ns:
            curves.append((label, ds, ns))
    _add_chart(story, _grain_size_chart(
        curves, "Sieve Analysis — Grain Size Distribution", "Diameter (mm)"))


def _build_perm_ch_section(story, st, project, samples):
    data = _load_results(perm_ch_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Permeability — Constant Head", "ASTM D2434", [
        "k_T (cm/s) = (Q x L) / (A x h x t)",
        "k_20 (cm/s) = k_T x (mu_T / mu_20)   [CRC Handbook viscosity table]",
    ])
    rows = [["Sample", "Mean k_20 (cm/s)", "Std dev k_20"]]
    labels, k_vals = [], []
    for label, r in data.items():
        k = r.get("mean_k_20")
        rows.append([label, _f_sci(k), _f_sci(r.get("std_k_20"))])
        labels.append(label)
        k_vals.append(k)
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, k_vals, "k_20 (cm/s)",
                                  "Hydraulic Conductivity CH", logscale=True))


def _build_perm_fh_section(story, st, project, samples):
    data = _load_results(perm_fh_st, project, samples)
    if not data:
        return
    _begin_test_section(story, st, "Permeability — Falling Head", "ASTM D5084", [
        "k_T (cm/s) = (a x L) / (A x t) x ln(h1 / h2)",
        "k_20 (cm/s) = k_T x (mu_T / mu_20)   [CRC Handbook viscosity table]",
    ])
    rows = [["Sample", "Mean k_20 (cm/s)", "Std dev k_20"]]
    labels, k_vals = [], []
    for label, r in data.items():
        k = r.get("mean_k_20")
        rows.append([label, _f_sci(k), _f_sci(r.get("std_k_20"))])
        labels.append(label)
        k_vals.append(k)
    story.append(_data_table(rows))
    story.append(Spacer(1, 6))
    _add_chart(story, _bar_chart(labels, k_vals, "k_20 (cm/s)",
                                  "Hydraulic Conductivity FH", logscale=True))


# ---------------------------------------------------------------------------
# Matplotlib chart helpers
# ---------------------------------------------------------------------------

def _mpl_buf(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def _bar_chart(labels, values, ylabel, title, logscale=False):
    if not _MPL:
        return None
    pairs = [(lb, v) for lb, v in zip(labels, values) if v is not None]
    if not pairs:
        return None
    lbs, vals = zip(*pairs)
    fig, ax = plt.subplots(figsize=(CHART_W / inch, CHART_H / inch))
    ax.bar(range(len(lbs)), vals,
           color="#7b6b4a", edgecolor="#2a2218", linewidth=0.5)
    ax.set_xticks(list(range(len(lbs))))
    ax.set_xticklabels(list(lbs), rotation=40, ha="right", fontsize=7)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.set_title(title, fontsize=9, fontweight="bold", color="#2a2218")
    ax.tick_params(axis="y", labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    if logscale:
        try:
            ax.set_yscale("log")
        except Exception:
            pass
    fig.patch.set_facecolor("#faf8f5")
    ax.set_facecolor("#faf8f5")
    fig.tight_layout(pad=0.4)
    return Image(_mpl_buf(fig), width=CHART_W, height=CHART_H)


def _grain_size_chart(curves, title, x_label="Diameter (mm)"):
    if not _MPL or not curves:
        return None
    palette = ["#7b6b4a", "#b5a07a", "#3a3028", "#a89060", "#5a5040"]
    fig, ax = plt.subplots(figsize=(GRAIN_W / inch, GRAIN_H / inch))
    for i, (label, xs, ys) in enumerate(curves):
        try:
            pairs = sorted((x, y) for x, y in zip(xs, ys) if x > 0)
            if not pairs:
                continue
            sx, sy = zip(*pairs)
            ax.semilogx(sx, sy, color=palette[i % len(palette)],
                        linewidth=1.4, label=label, marker="o", markersize=2)
        except Exception:
            continue
    ax.set_ylim(0, 100)
    ax.set_xlabel(x_label, fontsize=8)
    ax.set_ylabel("Cumulative % finer", fontsize=8)
    ax.set_title(title, fontsize=9, fontweight="bold", color="#2a2218")
    ax.grid(True, which="both", linestyle="--", linewidth=0.4, color="#d8cfb8")
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    for xv, lbl in [(0.002, "Clay|Silt"), (0.063, "Silt|Sand"), (2.0, "Sand|Gravel")]:
        ax.axvline(x=xv, color="#c9c0a6", linewidth=0.8, linestyle=":")
        ax.text(xv, 101, lbl, fontsize=5, color="#6a5f4e", ha="center", va="bottom")
    if len(curves) > 1:
        ax.legend(fontsize=7, framealpha=0.6)
    fig.patch.set_facecolor("#faf8f5")
    ax.set_facecolor("#faf8f5")
    fig.tight_layout(pad=0.4)
    return Image(_mpl_buf(fig), width=GRAIN_W, height=GRAIN_H)


def _add_chart(story: list, img) -> None:
    if img is not None:
        story.append(img)


# ---------------------------------------------------------------------------
# ReportLab table helpers
# ---------------------------------------------------------------------------

def _plain_style() -> TableStyle:
    return TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor(BRONZE)),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.HexColor(CREAM)),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1,  0), 8),
        ("FONTNAME",       (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE",       (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.HexColor(CREAM), colors.HexColor(LIGHT)]),
        ("GRID",           (0, 0), (-1, -1), 0.4, colors.HexColor(RULE)),
        ("TOPPADDING",     (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 3),
        ("LEFTPADDING",    (0, 0), (-1, -1), 5),
    ])


def _data_table(rows: list[list[str]]) -> Table:
    n_cols = len(rows[0]) if rows else 1
    avail = 7.0 * inch
    first_col = min(1.4 * inch, avail * 0.25)
    rest = (avail - first_col) / max(n_cols - 1, 1)
    col_w = [first_col] + [rest] * (n_cols - 1)
    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    tbl.setStyle(_plain_style())
    return tbl


def _kv_table(rows: list[tuple[str, str]]) -> Table:
    tbl = Table(
        [[
            Paragraph(k, ParagraphStyle("rp_kk", fontName="Helvetica-Bold",
                                        fontSize=9,
                                        textColor=colors.HexColor(BRONZE))),
            Paragraph(v, ParagraphStyle("rp_kv", fontSize=9,
                                        textColor=colors.HexColor(INK))),
        ] for k, v in rows],
        colWidths=[2.2 * inch, 4.8 * inch],
    )
    tbl.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1),
         [colors.HexColor(CREAM), colors.HexColor(LIGHT)]),
        ("GRID",          (0, 0), (-1, -1), 0.3, colors.HexColor(RULE)),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
    ]))
    return tbl


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _load_results(storage_mod, project, samples) -> dict[str, dict]:
    out = {}
    for s in samples:
        rec = storage_mod.load_record(project, s.label) or {}
        r = rec.get("results", {})
        if r:
            out[s.label] = r
    return out


def _f(v: Any, dec: int = 4) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.{dec}f}"
    except (TypeError, ValueError):
        return "—"


def _f_sci(v: Any) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.2e}"
    except (TypeError, ValueError):
        return "—"


def _dval(d_values: dict, key: int) -> str:
    v = d_values.get(str(key)) or d_values.get(key)
    return _f(v, 2)
