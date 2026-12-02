"""
Sample Data Hub tabs for the derived Kozeny–Carman estimates.

  KCTab          (K·KC)     — PSD-only: D10 + measured ρd + Gs
  KCOrganicTab   (K·KC·OM)  — organic-corrected: adds LOI-based estimates
                              of ρd (Adams) and WHC → porosity routes

Both are live: they re-read upstream records whenever the hub re-renders,
and nothing is saved except the exported PDF.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QDoubleSpinBox, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QRadioButton,
    QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..models import Project, Sample
from ..tests.kozeny_carman import calc, report as kc_report, sources
from ..tests.kozeny_carman import reference as kc_reference
from ..tests.kozeny_carman.protocol import (
    D10_SOURCE_LABELS, D10_SOURCES, DEFAULT_ASSUMED_GS, EQUATIONS, GS_ASSUMED,
    GS_MEASURED, N_MEASURED, ROUTES, route_key, route_label,
)

_LABEL = "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15;"
_MUTED = "font-family: 'Cambria', serif; font-size: 12px; font-style: italic; color: #6a6758;"
_BOX = ("QFrame { background-color: #efe8d4; border: 1px solid #ddd5bb; "
        "border-left: 3px solid #2a4a33; }")
_MONO = "font-family: 'Consolas', monospace; font-size: 11px; color: #3a3028;"


def _fmt(v: float | None, fmt: str, unit: str = "") -> str:
    return "—" if v is None else f"{format(v, fmt)}{(' ' + unit) if unit else ''}"


def _open_pdf(parent: QWidget, path) -> None:
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError as e:
            QMessageBox.warning(parent, "Could not open PDF",
                                f"Generated at {path}\n\nYour OS refused to open it: {e}")


class _KCBaseTab(QWidget):
    """Shared controls: D10 source picker, Gs measured/assumed, results box."""

    TITLE = ""

    def __init__(self, project: Project, sample: Sample, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._project = project
        self._sample = sample
        self._inputs = sources.gather(project, sample.label)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(24, 24, 24, 24)
        self._layout.setSpacing(12)
        scroll.setWidget(body)
        outer.addWidget(scroll)

        head = QLabel(self.TITLE)
        head.setStyleSheet("font-family: 'Cambria', serif; font-size: 18px; color: #1c1a15;")
        self._layout.addWidget(head)
        sub = QLabel("Derived estimate — recalculated from this sample's saved test "
                     "records. Nothing is entered or saved here except the PDF.")
        sub.setWordWrap(True)
        sub.setStyleSheet(_MUTED)
        self._layout.addWidget(sub)

        # --- D10 source -------------------------------------------------
        row = QHBoxLayout()
        lbl = QLabel("D10 from:")
        lbl.setStyleSheet(_LABEL)
        self._d10_combo = QComboBox()
        self._d10_combo.setMinimumWidth(380)
        first_valid = -1
        for src in D10_SOURCES:  # preference order
            if not self._inputs.d10_record_present.get(src):
                continue
            d10 = self._inputs.d10_mm.get(src)
            txt = (f"{D10_SOURCE_LABELS[src]}  —  D10 = {d10:.4f} mm" if d10
                   else f"{D10_SOURCE_LABELS[src]}  —  curve does not reach 10 % finer")
            self._d10_combo.addItem(txt, src)
            if d10 and first_valid < 0:
                first_valid = self._d10_combo.count() - 1
        if self._d10_combo.count() == 0:
            self._d10_combo.addItem("Pending — no particle-size test recorded", None)
        if first_valid >= 0:
            self._d10_combo.setCurrentIndex(first_valid)
        self._d10_combo.currentIndexChanged.connect(lambda *_: self.recalculate())
        row.addWidget(lbl)
        row.addWidget(self._d10_combo)
        row.addStretch()
        self._layout.addLayout(row)

        # --- Gs ---------------------------------------------------------
        gs_row = QHBoxLayout()
        gl = QLabel("Specific gravity:")
        gl.setStyleSheet(_LABEL)
        gs_row.addWidget(gl)
        self._gs_group = QButtonGroup(self)
        gm = self._inputs.gs_measured
        self._gs_meas = QRadioButton(
            f"Measured (SG test)  Gs = {gm:.3f}" if gm else "Measured — SG not yet recorded")
        self._gs_meas.setEnabled(gm is not None)
        self._gs_assumed = QRadioButton("Assumed  Gs =")
        self._gs_group.addButton(self._gs_meas)
        self._gs_group.addButton(self._gs_assumed)
        self._gs_spin = QDoubleSpinBox()
        self._gs_spin.setRange(1.00, 3.50)
        self._gs_spin.setDecimals(3)
        self._gs_spin.setSingleStep(0.01)
        self._gs_spin.setValue(DEFAULT_ASSUMED_GS)
        self._gs_spin.setFixedWidth(90)
        (self._gs_meas if gm is not None else self._gs_assumed).setChecked(True)
        self._gs_spin.setEnabled(self._gs_assumed.isChecked())
        self._gs_assumed.toggled.connect(self._gs_spin.setEnabled)
        self._gs_group.buttonToggled.connect(lambda *_: self.recalculate())
        self._gs_spin.valueChanged.connect(lambda *_: self.recalculate())
        gs_row.addWidget(self._gs_meas)
        gs_row.addSpacing(12)
        gs_row.addWidget(self._gs_assumed)
        gs_row.addWidget(self._gs_spin)
        gs_row.addStretch()
        self._layout.addLayout(gs_row)

        self._ready = False  # subclasses set True once their widgets exist

    # ---- shared helpers ------------------------------------------------ #

    def _d10(self) -> tuple[float | None, str | None]:
        src = self._d10_combo.currentData()
        return (self._inputs.d10_mm.get(src) if src else None), src

    def _gs(self) -> tuple[float | None, str]:
        if self._gs_meas.isChecked() and self._inputs.gs_measured is not None:
            return self._inputs.gs_measured, GS_MEASURED
        return self._gs_spin.value(), GS_ASSUMED

    def _result_box(self) -> tuple[QFrame, QLabel]:
        box = QFrame()
        box.setStyleSheet(_BOX)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(16, 12, 16, 12)
        lbl = QLabel()
        lbl.setTextFormat(Qt.RichText)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(_LABEL + " border: none;")
        bl.addWidget(lbl)
        return box, lbl

    def _equations(self, keys: tuple[str, ...]) -> None:
        cap = QLabel("Method")
        cap.setStyleSheet("font-family: 'Segoe UI'; font-size: 11px; font-weight: 600; "
                          "letter-spacing: 1px; color: #7b6b4a;")
        self._layout.addWidget(cap)
        for k in keys:
            q = QLabel(EQUATIONS[k])
            q.setWordWrap(True)
            q.setStyleSheet(_MONO)
            q.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self._layout.addWidget(q)

    def _actions(self, extra: list[QPushButton] | None = None) -> None:
        row = QHBoxLayout()
        for b in extra or []:
            row.addWidget(b)
        row.addStretch()
        pdf = QPushButton("Export PDF")
        pdf.clicked.connect(self._export_pdf)
        row.addWidget(pdf)
        self._layout.addLayout(row)

    def recalculate(self) -> None:
        if self._ready:
            self._render()

    def _render(self) -> None:  # pragma: no cover — overridden
        raise NotImplementedError

    def _export_pdf(self) -> None:  # pragma: no cover — overridden
        raise NotImplementedError


# ---------------------------------------------------------------------------
# PSD-only
# ---------------------------------------------------------------------------

class KCTab(_KCBaseTab):
    TITLE = "Kozeny–Carman  ·  from particle-size distribution"

    def __init__(self, project: Project, sample: Sample, parent: QWidget | None = None) -> None:
        super().__init__(project, sample, parent)
        si = self._inputs
        rho = si.rho_d
        dl = QLabel(f"Dry density:  ρd = {rho:.3f} g/cm³   ({si.rho_d_source})" if rho is not None
                    else "Dry density:  Pending — record Density, or MC with specimen volume")
        dl.setStyleSheet(_LABEL)
        dl.setWordWrap(True)
        self._layout.addWidget(dl)

        n_row = QHBoxLayout()
        nl = QLabel("Porosity:")
        nl.setStyleSheet(_LABEL)
        self._n_combo = QComboBox()
        if si.n_measured is not None:
            self._n_combo.addItem(
                f"Measured — n = {si.n_measured:.4f} (Density, saturated specimen)", N_MEASURED)
        self._n_combo.addItem("From ρd and Gs — n = 1 − ρd/(Gs·ρw)", "gs")
        self._n_combo.currentIndexChanged.connect(lambda *_: self.recalculate())
        n_row.addWidget(nl)
        n_row.addWidget(self._n_combo)
        n_row.addStretch()
        self._layout.addLayout(n_row)

        box, self._res = self._result_box()
        self._layout.addWidget(box)
        self._equations(("kc", "n_sat", "n_gs", "e"))
        self._actions()
        self._layout.addStretch()
        self._ready = True
        self.recalculate()

    def _compute(self) -> calc.KCResult:
        d10, src = self._d10()
        gs, gs_src = self._gs()
        si = self._inputs
        return calc.compute_kc_psd(
            d10, src, si.rho_d, gs, gs_src,
            rho_d_source=si.rho_d_source, n_measured=si.n_measured,
            use_measured_n=self._n_combo.currentData() == N_MEASURED,
        )

    def _render(self) -> None:
        r = self._compute()
        lines = [
            f"D10 = {_fmt(r.d10_mm, '.4f', 'mm')}",
            f"Gs = {_fmt(r.gs, '.3f')}  ({'measured' if r.gs_source == GS_MEASURED else 'assumed'})",
            f"Porosity n = {_fmt(r.porosity, '.4f')}"
            + ("  (measured — saturated specimen)" if r.n_source == N_MEASURED
               else "  (from ρd and Gs)" if r.porosity is not None else "")
            + f"   ·   Void ratio e = {_fmt(r.void_ratio, '.4f')}",
            f"<b>k₂₀ = {_fmt(r.k20_cm_s, '.2e', 'cm/s')}</b>",
        ]
        if r.warnings:
            lines += [f"<span style='color:#a24518'>• {w}</span>" for w in r.warnings]
        self._res.setText("<br>".join(lines))

    def _export_pdf(self) -> None:
        try:
            path = kc_report.generate_psd_report(self._project, self._sample, self._compute())
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Could not generate PDF", f"Report generation failed:\n\n{e}")
            return
        _open_pdf(self, path)


# ---------------------------------------------------------------------------
# Organic-corrected
# ---------------------------------------------------------------------------

_AUTO = "__auto__"


class KCOrganicTab(_KCBaseTab):
    TITLE = "Kozeny–Carman  ·  organic-corrected (LOI)"

    def __init__(self, project: Project, sample: Sample, parent: QWidget | None = None) -> None:
        super().__init__(project, sample, parent)
        self._ref = kc_reference.load_reference()

        si = self._inputs
        info = QLabel(
            f"LOI = {_fmt(si.loi_pct, '.2f', '%')}"
            + ("" if si.loi_pct is not None else "  (Pending — LOI not yet recorded)")
            + f"   ·   Measured ρd = {_fmt(si.rho_d, '.3f', 'g/cm³')}"
            + (f" ({si.rho_d_source})" if si.rho_d_source else "")
            + f"   ·   Measured n = {_fmt(si.n_measured, '.4f')}"
            + f"   ·   Measured WHC = {_fmt(si.whc_pct, '.1f', '%')}"
        )
        info.setStyleSheet(_LABEL)
        info.setWordWrap(True)
        self._layout.addWidget(info)

        self._ref_lbl = QLabel()
        self._ref_lbl.setStyleSheet(_MUTED)
        self._ref_lbl.setWordWrap(True)
        self._layout.addWidget(self._ref_lbl)

        route_row = QHBoxLayout()
        rl = QLabel("Adopted route:")
        rl.setStyleSheet(_LABEL)
        self._route_combo = QComboBox()
        self._route_combo.addItem("Auto — measured data first", _AUTO)
        for rho_src, n_src in ROUTES:
            self._route_combo.addItem(route_label(rho_src, n_src), route_key(rho_src, n_src))
        self._route_combo.currentIndexChanged.connect(lambda *_: self.recalculate())
        route_row.addWidget(rl)
        route_row.addWidget(self._route_combo)
        route_row.addStretch()
        self._layout.addLayout(route_row)

        self._table = QTableWidget(len(ROUTES), 6)
        self._table.setHorizontalHeaderLabels(
            ["Route", "ρd (g/cm³)", "WHC (%)", "n", "e", "k₂₀ (cm/s)"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.NoSelection)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.setFixedHeight(34 + 30 * len(ROUTES))
        self._layout.addWidget(self._table)

        box, self._res = self._result_box()
        self._layout.addWidget(box)
        self._equations(("kc", "n_sat", "n_gs", "n_whc", "adams", "whc_som"))

        ref_btn = QPushButton("Reference relations…")
        ref_btn.setObjectName("secondary")
        ref_btn.setToolTip("View / edit the organic-content relations and attach their graphs.")
        ref_btn.clicked.connect(self._open_reference)
        self._actions([ref_btn])
        self._layout.addStretch()
        self._ready = True
        self.recalculate()

    def _compute(self) -> calc.KCOrganicResult:
        d10, src = self._d10()
        gs, gs_src = self._gs()
        pref = self._route_combo.currentData()
        return calc.compute_kc_organic(
            d10, src, self._inputs.loi_pct, gs, gs_src,
            self._inputs.rho_d, self._inputs.whc_pct, self._ref,
            preferred_route=None if pref == _AUTO else pref,
            n_measured=self._inputs.n_measured,
        )

    def _render(self) -> None:
        ref = self._ref
        rr, wr = ref["rho_d_relation"], ref["whc_relation"]
        self._ref_lbl.setText(
            f"Reference: Adams ρ_OM = {rr['rho_om']}, ρ_min = {rr['rho_min']} g/cm³ "
            f"(R² {rr.get('r2')})  ·  SOM–WHC a = {wr['a']}, b = {wr['b']} (R² {wr.get('r2')})"
            + ("  ·  GAIA defaults" if ref.get("is_default")
               else f"  ·  updated {str(ref.get('updated_at') or '')[:10]} by {ref.get('updated_by')}")
        )

        r = self._compute()
        bold = self._table.font()
        bold.setBold(True)
        for i, rt in enumerate(r.routes):
            whc_txt = "—" if rt.whc_pct is None else f"{rt.whc_pct:.1f} ({rt.whc_source})"
            cells = [
                rt.label + (f"   — {rt.note}" if rt.note else ""),
                _fmt(rt.rho_d, ".3f"), whc_txt, _fmt(rt.porosity, ".4f"),
                _fmt(rt.void_ratio, ".3f"), _fmt(rt.k20_cm_s, ".2e"),
            ]
            for j, txt in enumerate(cells):
                item = QTableWidgetItem(("▶ " if j == 0 and rt.key == r.adopted_key else "") + txt)
                if rt.key == r.adopted_key:
                    item.setFont(bold)
                if j > 0:
                    item.setTextAlignment(Qt.AlignCenter)
                self._table.setItem(i, j, item)

        ad = r.adopted
        lines = [
            f"D10 = {_fmt(r.d10_mm, '.4f', 'mm')}   ·   LOI = {_fmt(r.loi_pct, '.2f', '%')}"
            f"   ·   Gs = {_fmt(r.gs, '.3f')} ({'measured' if r.gs_source == GS_MEASURED else 'assumed'})",
            f"ρd from LOI (Adams) = {_fmt(r.rho_d_estimated, '.3f', 'g/cm³')}   ·   "
            f"WHC from LOI = {_fmt(r.whc_estimated_pct, '.1f', '%')}",
            f"<b>Adopted: {ad.label if ad else '—'}   →   "
            f"k₂₀ = {_fmt(ad.k20_cm_s if ad else None, '.2e', 'cm/s')}</b>",
        ]
        if r.warnings:
            lines += [f"<span style='color:#a24518'>• {w}</span>" for w in r.warnings]
        self._res.setText("<br>".join(lines))

    def _open_reference(self) -> None:
        from .organic_reference_dialog import OrganicReferenceDialog
        if OrganicReferenceDialog(self).exec():
            self._ref = kc_reference.load_reference()
            self.recalculate()

    def _export_pdf(self) -> None:
        try:
            path = kc_report.generate_om_report(
                self._project, self._sample, self._compute(), self._ref)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Could not generate PDF", f"Report generation failed:\n\n{e}")
            return
        _open_pdf(self, path)
