"""
Organic-content reference relations — entry dialog (lab-wide).

Lets the user state / edit the two relations the organic-corrected
Kozeny–Carman estimate uses, and attach the source graphs:

  1. Dry bulk density vs. organic content — Adams (1973) mixing model
        1/ρd = f_OM/ρ_OM + (1 − f_OM)/ρ_min,   f_OM = LOI/100
  2. Organic matter vs. water holding capacity — saturating fit
        SOM = a·WHC/(b + WHC)

Saving keeps the previous values in the reference file's history
(entered-by + reason ≥ 10 chars once a saved reference exists).
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from ..tests.kozeny_carman import reference as kc_reference
from ..tests.kozeny_carman.protocol import EQUATIONS

MIN_REASON_LEN = 10

_EQ_STYLE = (
    "font-family: 'Cambria', serif; font-size: 13px; color: #1c1a15; "
    "background: #efe8d4; border: 1px solid #ddd5bb; padding: 6px;"
)


def _dspin(lo: float, hi: float, dec: int, val: float, step: float = 0.01) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    s.setFixedWidth(120)
    return s


class _RelationBox(QGroupBox):
    """One relation: equation, parameters, calibration range, source, graph."""

    def __init__(self, key: str, rel: dict[str, Any], params: list[tuple], eq_text: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(rel.get("title", key), parent)
        self._key = key
        self._rel = copy.deepcopy(rel)
        self._graph_file: str | None = rel.get("graph_file")

        lay = QVBoxLayout(self)
        eq = QLabel(eq_text)
        eq.setWordWrap(True)
        eq.setStyleSheet(_EQ_STYLE)
        eq.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(eq)

        form = QFormLayout()
        self._param_spins: dict[str, QDoubleSpinBox] = {}
        for name, label, lo, hi, dec in params:
            sp = _dspin(lo, hi, dec, float(rel.get(name) or 0.0))
            self._param_spins[name] = sp
            form.addRow(label, sp)
        self._r2 = _dspin(0.0, 1.0, 3, float(rel.get("r2") or 0.0))
        form.addRow("R²", self._r2)
        self._npts = QSpinBox()
        self._npts.setRange(0, 100000)
        self._npts.setValue(int(rel.get("n_points") or 0))
        self._npts.setFixedWidth(120)
        form.addRow("Data points (n)", self._npts)
        rng = QHBoxLayout()
        self._loi_min = _dspin(0.0, 100.0, 1, float(rel.get("loi_min") or 0.0), 0.5)
        self._loi_max = _dspin(0.0, 100.0, 1, float(rel.get("loi_max") or 100.0), 0.5)
        rng.addWidget(self._loi_min)
        rng.addWidget(QLabel("to"))
        rng.addWidget(self._loi_max)
        rng.addWidget(QLabel("% LOI"))
        rng.addStretch()
        form.addRow("Calibration range", rng)
        self._source = QPlainTextEdit(rel.get("source") or "")
        self._source.setFixedHeight(54)
        form.addRow("Source / notes", self._source)
        lay.addLayout(form)

        # Graph
        g_row = QHBoxLayout()
        self._thumb = QLabel()
        self._thumb.setFixedSize(300, 210)
        self._thumb.setAlignment(Qt.AlignCenter)
        self._thumb.setStyleSheet(
            "background: #faf8f5; border: 1px dashed #c9c0a6; color: #8f8a76;")
        g_row.addWidget(self._thumb)
        g_btns = QVBoxLayout()
        attach = QPushButton("Attach graph…")
        attach.clicked.connect(self._attach)
        remove = QPushButton("Remove graph")
        remove.setObjectName("secondary")
        remove.clicked.connect(self._remove)
        g_btns.addWidget(attach)
        g_btns.addWidget(remove)
        g_btns.addStretch()
        g_row.addLayout(g_btns)
        g_row.addStretch()
        lay.addLayout(g_row)
        self._refresh_thumb()

    def _refresh_thumb(self) -> None:
        p = kc_reference.graph_path(self._graph_file)
        if p is None:
            self._thumb.setPixmap(QPixmap())
            self._thumb.setText("No graph attached")
            return
        pm = QPixmap(str(p))
        self._thumb.setPixmap(pm.scaled(self._thumb.size(), Qt.KeepAspectRatio,
                                        Qt.SmoothTransformation))

    def _attach(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Attach reference graph", "", "Images (*.png *.jpg *.jpeg)")
        if not path:
            return
        try:
            self._graph_file = kc_reference.import_graph(Path(path), self._key)
        except OSError as e:
            QMessageBox.critical(self, "Could not attach graph", str(e))
            return
        self._refresh_thumb()

    def _remove(self) -> None:
        self._graph_file = None
        self._refresh_thumb()

    def set_values(self, rel: dict[str, Any]) -> None:
        for name, sp in self._param_spins.items():
            sp.setValue(float(rel.get(name) or 0.0))
        self._r2.setValue(float(rel.get("r2") or 0.0))
        self._npts.setValue(int(rel.get("n_points") or 0))
        self._loi_min.setValue(float(rel.get("loi_min") or 0.0))
        self._loi_max.setValue(float(rel.get("loi_max") or 100.0))
        self._source.setPlainText(rel.get("source") or "")

    def value(self) -> dict[str, Any]:
        out = copy.deepcopy(self._rel)
        for name, sp in self._param_spins.items():
            out[name] = round(sp.value(), sp.decimals())
        out.update({
            "r2": round(self._r2.value(), 3),
            "n_points": self._npts.value(),
            "loi_min": self._loi_min.value(),
            "loi_max": self._loi_max.value(),
            "source": self._source.toPlainText().strip(),
            "graph_file": self._graph_file,
        })
        return out

    def errors(self) -> list[str]:
        errs = []
        if self._loi_min.value() >= self._loi_max.value():
            errs.append(f"{self.title()}: calibration range min must be below max.")
        for name, sp in self._param_spins.items():
            if sp.value() <= 0:
                errs.append(f"{self.title()}: {name} must be > 0.")
        return errs


class OrganicReferenceDialog(QDialog):
    """Edit the organic-content reference relations and attach their graphs."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Organic-content reference relations")
        self.setMinimumSize(720, 760)
        self._ref = kc_reference.load_reference()

        outer = QVBoxLayout(self)
        eyebrow = QLabel("§ REFERENCE · KOZENY–CARMAN ORGANIC CORRECTION")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Organic content → density / porosity")
        title.setStyleSheet("font-family: 'Cambria', serif; font-size: 20px; color: #1c1a15;")
        status = (
            "Using GAIA default fits — not yet saved. Replace with your lab's calibration if you have one."
            if self._ref.get("is_default") else
            f"Last updated {str(self._ref.get('updated_at') or '—')[:19].replace('T', ' ')} "
            f"by {self._ref.get('updated_by') or '—'}  ·  "
            f"{len(self._ref.get('history') or [])} previous version(s) kept."
        )
        st = QLabel(status)
        st.setStyleSheet("font-family: 'Cambria', serif; font-style: italic; color: #6a6758;")
        outer.addWidget(eyebrow)
        outer.addWidget(title)
        outer.addWidget(st)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        bl = QVBoxLayout(body)

        self._rho_box = _RelationBox(
            "rho_d_relation", self._ref["rho_d_relation"],
            [("rho_om", "ρ_OM  (g/cm³)", 0.001, 5.0, 3),
             ("rho_min", "ρ_min  (g/cm³)", 0.1, 5.0, 3)],
            "Adams (1973) mixing model\n" + EQUATIONS["adams"],
        )
        self._whc_box = _RelationBox(
            "whc_relation", self._ref["whc_relation"],
            [("a", "a  (% LOI, asymptote)", 0.1, 10000.0, 2),
             ("b", "b  (% WHC, half-saturation)", 0.1, 100000.0, 2)],
            "Saturating (hyperbolic) fit\n" + EQUATIONS["whc_som"]
            + "\nPorosity then: " + EQUATIONS["n_whc"],
        )
        bl.addWidget(self._rho_box)
        bl.addWidget(self._whc_box)
        bl.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        form = QFormLayout()
        self._by = QLineEdit()
        self._by.setPlaceholderText("Name of the person entering these values")
        form.addRow("Entered by", self._by)
        self._reason = QLineEdit()
        self._reason.setPlaceholderText(
            "Initial entry" if self._ref.get("is_default")
            else f"Why are the values changing? (≥ {MIN_REASON_LEN} characters)")
        form.addRow("Reason", self._reason)
        outer.addLayout(form)

        btns = QHBoxLayout()
        defaults = QPushButton("Restore GAIA defaults")
        defaults.setObjectName("secondary")
        defaults.clicked.connect(self._restore_defaults)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save reference")
        save.clicked.connect(self._save)
        btns.addWidget(defaults)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(save)
        outer.addLayout(btns)

    def _restore_defaults(self) -> None:
        self._rho_box.set_values(kc_reference.DEFAULT_REFERENCE["rho_d_relation"])
        self._whc_box.set_values(kc_reference.DEFAULT_REFERENCE["whc_relation"])

    def _save(self) -> None:
        errs = self._rho_box.errors() + self._whc_box.errors()
        by = self._by.text().strip()
        reason = self._reason.text().strip()
        if not by:
            errs.append("'Entered by' is required.")
        if self._ref.get("is_default"):
            reason = reason or "Initial entry"
        elif len(reason) < MIN_REASON_LEN:
            errs.append(f"Reason must be at least {MIN_REASON_LEN} characters.")
        if errs:
            QMessageBox.warning(self, "Cannot save", "\n".join(errs))
            return
        try:
            kc_reference.save_reference(self._rho_box.value(), self._whc_box.value(), by, reason)
        except OSError as e:
            QMessageBox.critical(self, "Could not save", str(e))
            return
        self.accept()
